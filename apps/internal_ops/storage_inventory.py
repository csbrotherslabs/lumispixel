"""Bounded, read-only B2 version listing; no object keys or payloads persisted."""
from datetime import datetime, timedelta
from time import monotonic
from hashlib import sha256
from pathlib import PurePosixPath
import re
from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.db import transaction
from django.utils import timezone
from apps.dashboard.tenant_integrity import consistent
from apps.galleries.models import Gallery, GalleryPhoto, GalleryMultipartUpload, GalleryStorageDeletion
from apps.galleries.object_keys import validate_gallery_object_key
from .models import StorageInventoryObservation

ASSETS = ("original", "thumbnail", "preview", "cover", "legacy", "unknown")
MAX_PAGES = 1000
PAGE_SIZE = 1000
FRESH_HOURS = 24
MAX_RUN_SECONDS = 600


def scope_id():
    return sha256(f"{settings.B2_ENDPOINT_URL}|{settings.B2_BUCKET_NAME}|{settings.GALLERY_STORAGE_ENVIRONMENT}|gallery-versions-v1".encode()).hexdigest()


def prefix():
    return f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/galleries/"


def classify(key):
    try:
        validate_gallery_object_key(key)
    except SuspiciousFileOperation:
        return "unknown", None
    name = key.removeprefix(f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/")
    parts = name.split("/")
    if parts[1] == "covers-v2":
        return "cover", name
    if parts[3] == "originals":
        return "original", name
    if parts[3] == "variants":
        return parts[4], name
    return "legacy", name


def empty_payload():
    return {"assets": {asset: {"current_bytes": 0, "retained_bytes": 0,
                                "current_count": 0, "retained_count": 0} for asset in ASSETS},
            "delete_markers": 0, "original_matches": 0, "original_size_mismatches": 0,
            "original_candidates": 0, "candidate_bytes": 0, "original_unresolved": 0,
            "tracked_uploads_or_deletions": 0, "unmatched_derivatives": 0}


def _chunks(items, size=200):
    for start in range(0, len(items), size):
        yield items[start:start+size]


def reconcile_page(current, totals, started):
    """Only canonical original candidates; no deletion authority, no missing-key claim."""
    for batch in _chunks(current):
        # Original names and expected derivative source names are bounded by page size.
        names = set()
        for key, size, asset, name, modified in batch:
            if asset == "original":
                names.add(name)
            elif asset in ("thumbnail", "preview"):
                parts = name.split("/")
                stem = PurePosixPath(parts[-1]).stem
                base = "/".join(parts[:3]) + "/originals/" + stem
                names.update(base + ext for ext in (".jpg", ".jpeg", ".png", ".webp"))
        photos = {}
        for subset in _chunks(list(names)):
            for p in consistent(GalleryPhoto.objects.filter(file__in=subset,
                    gallery_id__in=consistent(Gallery.objects.all()).values("pk"))).values(
                    "file", "photographer_id", "gallery_id", "file_size", "status"):
                parts = p["file"].split("/")
                if parts[1:3] == [str(p["photographer_id"]), str(p["gallery_id"])]:
                    photos.setdefault(p["file"], []).append(p)
        from apps.galleries.derivatives import derivative_name
        derivative_sources = set()
        for name in photos:
            try:
                derivative_sources.update(derivative_name(name, v) for v in ("thumbnail", "preview"))
            except ValueError:
                pass
        keys = [row[0] for row in batch]
        # Any retained lifecycle record is conservative evidence against an orphan claim.
        tracked = set(GalleryMultipartUpload.objects.filter(object_key__in=keys).values_list("object_key", flat=True))
        tracked.update(GalleryStorageDeletion.objects.filter(storage_backend="b2", object_key__in=keys).values_list("object_key", flat=True))
        for key, size, asset, name, modified in batch:
            if asset in ("thumbnail", "preview"):
                if name not in derivative_sources and key not in tracked:
                    totals["unmatched_derivatives"] += 1
                continue
            if asset != "original":
                continue
            matches = photos.get(name, [])
            if len(matches) == 1 and matches[0]["status"] == GalleryPhoto.Status.COMPLETED:
                totals["original_matches"] += 1
                if matches[0]["file_size"] != size:
                    totals["original_size_mismatches"] += 1
            elif key in tracked:
                totals["tracked_uploads_or_deletions"] += 1
            elif not matches and re.fullmatch(r"[0-9a-f]{32}\.(jpg|jpeg|png|webp)", name.rsplit("/", 1)[-1]) and isinstance(modified, datetime) and timezone.is_aware(modified) and modified <= started - timedelta(hours=24):
                # DB may contain quarantined or non-completed rows excluded above.
                # Check raw references in one batch query below, never label them orphans.
                totals["original_candidates"] += 1
                totals["candidate_bytes"] += size
            else:
                totals["original_unresolved"] += 1
        # Remove candidates with any raw DB reference (including inconsistent records).
        candidate_names = [name for key, size, asset, name, modified in batch
            if asset == "original" and not photos.get(name) and key not in tracked
            and re.fullmatch(r"[0-9a-f]{32}\.(jpg|jpeg|png|webp)", name.rsplit("/",1)[-1])
            and isinstance(modified, datetime) and timezone.is_aware(modified) and modified <= started-timedelta(hours=24)]
        if candidate_names:
            raw = set(GalleryPhoto._base_manager.filter(file__in=candidate_names).values_list("file",flat=True))
            for key,size,asset,name,modified in batch:
                if name in raw and name in candidate_names:
                    totals["original_candidates"] -= 1
                    totals["candidate_bytes"] -= size
                    totals["original_unresolved"] += 1


def collect_inventory(client, *, max_pages=20, now=None):
    if type(max_pages) is not int or not 1 <= max_pages <= MAX_PAGES:
        raise ValueError("Invalid inventory page budget.")
    started = now or timezone.now()
    totals = empty_payload()
    pages, status, reason = 0, "partial", "page_budget"
    seen_markers = set()
    marker = {}
    deadline = monotonic() + MAX_RUN_SECONDS
    try:
        for _ in range(max_pages):
            if monotonic() >= deadline:
                reason = "time_budget"
                break
            response = client.list_object_versions(Bucket=settings.B2_BUCKET_NAME, Prefix=prefix(),
                                                   MaxKeys=PAGE_SIZE, **marker)
            versions = response.get("Versions", [])
            deletes = response.get("DeleteMarkers", [])
            if not isinstance(versions, list) or not isinstance(deletes, list) or len(versions)+len(deletes)>PAGE_SIZE:
                raise ValueError("Invalid inventory page")
            page_totals = empty_payload()
            current = []
            latest_keys = set()
            for item in versions:
                key, size, latest = item["Key"], item["Size"], item["IsLatest"]
                if not isinstance(key,str) or not key.startswith(prefix()) or type(size) is not int or size<0 or type(latest) is not bool:
                    raise ValueError("Invalid inventory item")
                if latest and key in latest_keys:
                    raise ValueError("Duplicate latest version")
                if latest:
                    latest_keys.add(key)
                asset, name = classify(key)
                state = "current" if latest else "retained"
                page_totals["assets"][asset][state+"_bytes"] += size
                page_totals["assets"][asset][state+"_count"] += 1
                if latest and name:
                    current.append((key,size,asset,name,item.get("LastModified")))
            for item in deletes:
                if not isinstance(item.get("Key"),str) or not item["Key"].startswith(prefix()):
                    raise ValueError("Invalid delete marker")
                page_totals["delete_markers"] += 1
            reconcile_page(current, page_totals, started)
            for asset in ASSETS:
                for field,value in page_totals["assets"][asset].items():
                    totals["assets"][asset][field] += value
            for field,value in page_totals.items():
                if field!="assets":
                    totals[field]+=value
            pages+=1
            if response.get("IsTruncated") is False:
                status,reason="complete",""
                break
            if response.get("IsTruncated") is not True:
                raise ValueError("Missing truncation evidence")
            next_key=response.get("NextKeyMarker")
            next_version=response.get("NextVersionIdMarker")
            if not isinstance(next_key,str) or not next_key.startswith(prefix()) or not isinstance(next_version,str) or not next_version:
                raise ValueError("Missing continuation evidence")
            new_marker={"KeyMarker":next_key,"VersionIdMarker":next_version}
            marker_key=(next_key,next_version)
            if marker_key in seen_markers:
                raise ValueError("Nonadvancing inventory page")
            seen_markers.add(marker_key)
            marker=new_marker
    except Exception:
        status, reason = ("partial" if pages else "unavailable"), "collection_failed"
    if not pages and status == 'partial':
        status = 'unavailable'
    finished=max(started,timezone.now())
    values={"started_at":started,"finished_at":finished,"status":status,"pages":pages,
            "payload":totals if pages else {},"reason":reason}
    with transaction.atomic():
        row,created=StorageInventoryObservation.objects.select_for_update().get_or_create(scope=scope_id(),defaults=values)
        if not created and row.started_at<=started:
            StorageInventoryObservation.objects.filter(scope=row.scope).update(**values)
    return status


def inventory_summary():
    unavailable = {"status":"Unavailable","counts":{k:None for k in empty_payload() if k!="assets"},"assets":[]}
    if settings.GALLERY_STORAGE_BACKEND!="b2":
        return {**unavailable, "reason":"Local backend; no B2 listing evidence"}
    row=StorageInventoryObservation.objects.filter(scope=scope_id()).first()
    if row is None:
        return {**unavailable,"reason":"No inventory observation"}
    payload=row.payload if isinstance(row.payload,dict) else {}
    assets=payload.get("assets",{})
    result={"status":row.get_status_display(),"reason":row.reason,"pages":row.pages,
            "started":row.started_at,"finished":row.finished_at,
            "stale":timezone.now()-row.finished_at>timedelta(hours=FRESH_HOURS),
            "assets":[{"label":asset.replace("_"," ").title(),**assets.get(asset,{})} for asset in ASSETS] if row.pages else [],
            "counts":{k:payload.get(k) for k in empty_payload() if k!="assets"}}
    if row.pages:
        result["current_bytes"]=sum(assets.get(a,{}).get("current_bytes",0) for a in ASSETS)
        result["retained_bytes"]=sum(assets.get(a,{}).get("retained_bytes",0) for a in ASSETS)
        result["observed_bytes"]=result["current_bytes"]+result["retained_bytes"]
    return result

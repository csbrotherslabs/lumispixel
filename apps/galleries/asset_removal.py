"""Asset-specific selection and execution inside the gallery consent transaction."""
from hashlib import sha256
import json

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import Http404

from .models import Album, GalleryPhoto
from .object_keys import validate_gallery_record_name

LIMIT = 50


def enabled():
    return getattr(settings, "GALLERY_ASSET_REMOVAL_ENABLED", False) is True


def eligible(gallery, kind):
    if kind == "photos":
        return GalleryPhoto.objects.filter(gallery=gallery, photographer_id=gallery.photographer_id,
            status=GalleryPhoto.Status.COMPLETED, is_visible=True).exclude(file="")
    if kind == "albums":
        return Album.objects.filter(gallery=gallery, cover_image="").exclude(visibility=Album.Visibility.HIDDEN)
    raise Http404


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def selection(gallery, kind, ids, *, lock):
    if not isinstance(ids, list) or not 1 <= len(ids) <= LIMIT or any(
            type(pk) is not int or not 0 < pk < 2**63 for pk in ids) or ids != sorted(set(ids)):
        raise Http404
    rows = eligible(gallery, kind).filter(pk__in=ids).order_by("pk")
    if lock:
        rows = rows.select_for_update()
    items = list(rows)
    if len(items) != len(ids):
        raise Http404
    if kind == "photos":
        identity = []
        for photo in items:
            try:
                key = validate_gallery_record_name(photo.file.name, photographer_id=gallery.photographer_id,
                                                   gallery_id=gallery.pk)
            except SuspiciousFileOperation:
                raise Http404 from None
            if "/variants/" in key:
                raise Http404
            identity.append([photo.pk, key, photo.original_name, photo.file_size])
    else:
        identity = [[album.pk, album.name] for album in items]
    # Keep filenames and object keys out of durable request evidence.
    return {"kind": kind, "ids": ids, "digest": fingerprint(identity)}, items


def submitted_scope(request, gallery, *, assets):
    if not assets:
        if any(k in request.POST for k in ("asset_kind", "asset_id", "asset_token")):
            raise Http404
        return None
    kinds = request.POST.getlist("asset_kind")
    raw = request.POST.getlist("asset_id")
    if not enabled() or len(kinds) != 1 or any(
            not (v.isascii() and v.isdecimal() and 1 <= len(v) <= 19 and not v.startswith("0")) for v in raw):
        raise Http404
    return selection(gallery, kinds[0], sorted(map(int, raw)), lock=True)[0]


def resolve(gallery, scope, *, lock=True):
    if not isinstance(scope, dict):
        raise Http404
    actual, items = selection(gallery, scope.get("kind"), scope.get("ids"), lock=lock)
    if scope != actual:
        raise Http404
    return items


def check_scope(request, proposal):
    if "asset_id" in request.POST or "asset_kind" in request.POST:
        raise Http404
    token = request.POST.getlist("asset_token")
    scope = proposal.asset_scope
    if scope is None:
        if token:
            raise Http404
    elif not enabled() or token != [fingerprint(scope)]:
        raise Http404


def remove_selection(gallery, proposal, items):
    from .card_derivatives import queue_card_refresh
    from .deletion_guard import delete_reviewed_assets
    from .storage_cleanup import _gallery_backend, dispatch_storage_cleanup_after_commit, enqueue_storage_deletions

    if proposal.asset_scope["kind"] == "albums":
        delete_reviewed_assets(gallery, proposal, Album)
        return
    from .storage_cleanup import require_pending_cleanup
    rows = enqueue_storage_deletions([{"storage_backend": _gallery_backend(), "object_key": p.file.name,
        "photographer_id": gallery.photographer_id, "gallery_id": gallery.pk} for p in items])
    require_pending_cleanup(rows)
    delete_reviewed_assets(gallery, proposal, GalleryPhoto)
    gallery.image_count = max(0, gallery.image_count - len(items))
    gallery.storage_used = max(0, gallery.storage_used - sum(p.file_size for p in items))
    gallery.save(update_fields=["image_count", "storage_used", "updated_at"])
    dispatch_storage_cleanup_after_commit()
    queue_card_refresh(gallery.pk)

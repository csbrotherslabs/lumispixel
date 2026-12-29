"""Only the worker reads sources. Delivery requires a live public policy and revision."""
import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.dashboard.tenant_integrity import consistent
from apps.galleries.models import Gallery, GalleryPhoto
from apps.galleries.sharing_policy import preference, public_preview
from .watermarks import social_mark
from apps.galleries.storage import gallery_photo_storage

from .imaging import render
from .models import Preview


def site_fixture():
    return getattr(settings, "SS1_SITE_FIXTURE", False) is True


def fixture_storage():
    from apps.core.upload_storage import UploadB2Storage
    from .ss1_stage import SITE_BUCKET

    if (not site_fixture() or settings.GALLERY_STORAGE_ENVIRONMENT != "dev"
            or settings.B2_SITE_BUCKET_NAME != SITE_BUCKET or settings.B2_BUCKET_NAME):
        raise ValueError("SS1 site storage is unavailable.")
    return UploadB2Storage(site=True)


def namespace():
    if site_fixture():
        return digest(["ss1-site-fixture-v1", settings.B2_ENDPOINT_URL, settings.B2_SITE_BUCKET_NAME])

    backend = settings.GALLERY_STORAGE_BACKEND
    location = ([settings.B2_ENDPOINT_URL, settings.B2_BUCKET_NAME, settings.GALLERY_STORAGE_ENVIRONMENT]
                if backend == "b2" else [str(settings.PRIVATE_MEDIA_ROOT)])
    return digest([backend, *location])


def digest(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


@dataclass(frozen=True)
class Source:
    revision: str
    photo: object
    options: dict


def resolve(gallery):
    if not gallery or not public_preview(gallery) or not preference(gallery, "show_cover"):
        return None
    if site_fixture():
        from .ss1_stage import SITE_TITLE
        if (gallery.name != SITE_TITLE or not preference(gallery, "show_title")
                or not gallery.cover_image or not gallery.cover_image.name.startswith("galleries/covers/")):
            return None
    photo = None
    if gallery.cover_image:
        identity = ["upload", gallery.cover_image.name]
    else:
        # Only explicit covers. Never auto-select the newest client photo.
        photo = consistent(GalleryPhoto.objects.all()).filter(
            gallery=gallery, photographer_id=gallery.photographer_id, is_cover=True, is_visible=True,
            status=GalleryPhoto.Status.COMPLETED,
        ).exclude(file="").order_by("pk").first()
        if not photo:
            return None
        identity = ["photo", photo.pk, photo.owned_file_name()]
    options = dict(x=gallery.cover_position_x, y=gallery.cover_position_y, zoom=gallery.cover_zoom,
                   fit=gallery.cover_fit, mark=social_mark(gallery, gallery.permissions, preview=True))
    revision = digest(["v1", gallery.public_id, gallery.photographer_id, gallery.name, identity, options])
    return Source(revision, photo, options)


def galleries():
    return consistent(Gallery.objects.all()).select_related("photographer", "permissions", "sharing_preferences")


def current(gallery_uuid, version=None):
    if not settings.SOCIAL_PREVIEWS_ENABLED:
        return None
    rows = Preview.objects.filter(namespace=namespace(), gallery_uuid=gallery_uuid, ready=True)
    if version is not None:
        rows = rows.filter(pk=version)
    row = rows.first()
    if row:
        source = resolve(galleries().filter(public_id=gallery_uuid).first())
        if source and source.revision == row.revision:
            return row
    return None


def preview_path(gallery_uuid):
    row = current(gallery_uuid)
    return reverse("galleries:social_preview", args=[gallery_uuid, row.pk]) if row else ""


def discard(row, storage):
    # Delete the receipt only after storage confirms success. Never remove a live row.
    with transaction.atomic():
        pending = Preview.objects.select_for_update().filter(pk=row.pk, namespace=namespace(), ready=False).first()
        if pending:
            storage.delete(pending.key)
            pending.delete()


def refresh(gallery_uuid):
    if not settings.SOCIAL_PREVIEWS_ENABLED:
        return "disabled"
    scope = namespace()
    rows = Preview.objects.filter(namespace=scope, gallery_uuid=gallery_uuid)
    gallery = galleries().filter(public_id=gallery_uuid).first()
    source = resolve(gallery)
    previous = rows.filter(ready=True).first()
    storage = fixture_storage() if site_fixture() else gallery_photo_storage()
    if previous and source and previous.revision == source.revision and storage.exists(previous.key):
        return "unchanged"
    if previous:
        rows.filter(pk=previous.pk).update(ready=False)
        discard(previous, storage)
    if not source:
        return "unavailable"
    handle = source.photo.open_owned_file("rb") if source.photo else gallery.cover_image.open("rb")
    with handle:
        data = render(handle, **source.options)
    # Persist intent before the external write. An interrupted worker leaves a recoverable receipt.
    # Celery sends text. Use the loaded UUID because receipt.key reads .hex before reload.
    receipt = rows.create(namespace=scope, gallery_uuid=gallery.public_id, revision=source.revision)
    saved = storage.save(receipt.key, ContentFile(data))
    if saved != receipt.key:
        raise RuntimeError("Unexpected social preview storage name")
    with transaction.atomic():
        # Serialize publication after image generation and storage I/O.
        locked = consistent(Gallery.objects.all()).select_for_update().filter(public_id=gallery_uuid).first()
        latest = resolve(locked)
        if (latest and latest.revision == source.revision and not rows.filter(ready=True).exists()
                and rows.filter(pk=receipt.pk, ready=False).update(ready=True)):
            return "generated"
    discard(receipt, storage)
    return "superseded"


def collect(limit=100):
    storage = fixture_storage() if site_fixture() else gallery_photo_storage()
    cutoff = timezone.now() - timedelta(hours=2)
    stale = Preview.objects.filter(namespace=namespace(), ready=False, created__lt=cutoff)
    failed = 0
    for row in stale.order_by("created")[:limit]:
        try:
            discard(row, storage)
        except Exception:
            failed += 1
    if failed:
        raise RuntimeError(f"Could not retire {failed} social preview objects")

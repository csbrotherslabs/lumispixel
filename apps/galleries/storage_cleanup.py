import logging
import re

from django.conf import settings
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.db import transaction
from django.utils import timezone

from .models import Gallery, GalleryPhoto, GalleryStorageDeletion
from .object_keys import validate_relative_gallery_name, validate_gallery_record_key, validate_gallery_record_name, validate_gallery_object_key
from .multipart_uploads import delete_object as delete_b2_object

logger = logging.getLogger(__name__)


def enqueue_storage_deletions(items):
    """Persist object cleanup intent before database records lose file references."""
    rows = []
    seen = set()
    for item in items:
        object_key = item["object_key"]
        if object_key and item["storage_backend"] == GalleryStorageDeletion.Backend.B2:
            if not object_key.startswith("private/"):
                object_key = f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/{validate_relative_gallery_name(object_key)}"
            validate_gallery_record_key(object_key, photographer_id=item.get('photographer_id'), gallery_id=item.get('gallery_id'))
        elif object_key:
            validate_gallery_record_name(object_key, photographer_id=item.get('photographer_id'), gallery_id=item.get('gallery_id'))
        key = (item["storage_backend"], object_key)
        if not item["object_key"] or key in seen:
            continue
        seen.add(key)
        rows.append(GalleryStorageDeletion(
            storage_backend=item["storage_backend"],
            object_key=object_key,
            photographer_id=item.get("photographer_id"),
            gallery_id=item.get("gallery_id"),
        ))
    # Derivatives share the original's lifecycle. Queue their deletion with
    # the original; missing objects are harmless to the S3 delete operation.
    extra = []
    for row in rows:
        if "/originals/" not in row.object_key:
            continue
        stem = row.object_key.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        prefix = row.object_key.rsplit("/originals/", 1)[0]
        from .derivatives import VARIANTS
        for variant in VARIANTS:
            derivative_key = f"{prefix}/variants/{variant}/{stem}.webp"
            key = (row.storage_backend, derivative_key)
            if key not in seen:
                seen.add(key)
                extra.append(GalleryStorageDeletion(
                    storage_backend=row.storage_backend,
                    object_key=derivative_key,
                    photographer_id=row.photographer_id,
                    gallery_id=row.gallery_id,
                ))
    rows.extend(extra)
    if rows:
        GalleryStorageDeletion.objects.bulk_create(rows, ignore_conflicts=True)
    return rows



def _cover_deletion_name(name, *, gallery_id, photographer_id):
    """Accept only generated cover variants tied to one deleted gallery."""
    name = validate_relative_gallery_name(name)
    parts = name.split("/")
    if (not photographer_id or not gallery_id or len(parts) != 6
            or parts[:4] != ["galleries", "covers-v2", str(gallery_id), "variants"]
            or parts[4] not in ("thumbnail", "preview")
            or not re.fullmatch(r"[0-9a-f]{64}\.webp", parts[5])):
        raise SuspiciousFileOperation("Invalid gallery cover deletion key.")
    return name


def _gallery_backend():
    return (GalleryStorageDeletion.Backend.B2 if settings.GALLERY_STORAGE_BACKEND == "b2"
            else GalleryStorageDeletion.Backend.DEFAULT)


def _cover_deletion_rows(gallery):
    from .cover_derivatives import cover_media_name, COVER_VARIANTS
    from .derivatives import derivative_name
    if not gallery.cover_image:
        return []
    backend = _gallery_backend()
    rows = []
    for variant in COVER_VARIANTS:
        name = _cover_deletion_name(derivative_name(cover_media_name(gallery), variant),
                                    gallery_id=gallery.pk, photographer_id=gallery.photographer_id)
        key = f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/{name}" if backend == "b2" else name
        if backend == "b2":
            validate_gallery_object_key(key)
        rows.append(GalleryStorageDeletion(storage_backend=backend, object_key=key,
                    photographer_id=gallery.photographer_id, gallery_id=gallery.pk))
    return rows


class CleanupConflict(PermissionDenied):
    """A destructive action cannot safely commit its storage intent."""


def require_pending_cleanup(rows):
    """A duplicate key must still have an actionable, matching cleanup record."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Verify storage intent inside the removal transaction.")
    by_backend = {}
    for row in rows:
        by_backend.setdefault(row.storage_backend, {})[row.object_key] = (row.photographer_id, row.gallery_id)
    for backend, expected in by_backend.items():
        keys = sorted(expected)
        for offset in range(0, len(keys), 500):
            batch = keys[offset:offset + 500]
            pending = GalleryStorageDeletion.objects.select_for_update().filter(
                storage_backend=backend, object_key__in=batch, completed_at__isnull=True,
                attempts__lt=settings.GALLERY_STORAGE_DELETION_MAX_ATTEMPTS,
            ).order_by("pk").values_list("object_key", "photographer_id", "gallery_id")
            actual = {key: (studio, gallery) for key, studio, gallery in pending}
            if any(actual.get(key) != expected[key] for key in batch):
                raise CleanupConflict("Storage cleanup requires reconciliation.")


def enqueue_gallery_storage_cleanup(galleries):
    """Called with authorized galleries in the same transaction as hard deletion."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Gallery storage intent requires a deletion transaction.")
    backend = _gallery_backend()
    items = []
    covers = []
    for gallery in galleries:
        for photo in gallery.photos.all():
            if photo.photographer_id != gallery.photographer_id:
                raise SuspiciousFileOperation("Gallery photo owner mismatch.")
            if photo.file and photo.file.name:
                items.append({"storage_backend": backend, "object_key": photo.file.name,
                              "photographer_id": gallery.photographer_id, "gallery_id": gallery.pk})
        covers.extend(_cover_deletion_rows(gallery))
    rows = enqueue_storage_deletions(items)
    if covers:
        GalleryStorageDeletion.objects.bulk_create(covers, ignore_conflicts=True)
    require_pending_cleanup(rows + covers)
    dispatch_storage_cleanup_after_commit()


def dispatch_storage_cleanup_after_commit():
    from .tasks import cleanup_gallery_storage_objects
    # The ledger survives a failed broker publish; Beat retries pending rows.
    transaction.on_commit(lambda: cleanup_gallery_storage_objects.apply_async(retry=False), robust=True)


def requeue_generated_variants_for_deleted_gallery(*, gallery=None, photo=None):
    """A derivative writer may finish after a gallery or photo was deleted.

    Rearm only the deterministic variants that worker could have written.
    Never delete variants still referenced by a live photo or cover.
    """
    if gallery is not None:
        if Gallery.objects.filter(pk=gallery.pk).exists():
            return
        rows = _cover_deletion_rows(gallery)
    else:
        if GalleryPhoto.objects.filter(gallery_id=photo.gallery_id,
                photographer_id=photo.photographer_id, file=photo.file.name).exists():
            return
        from .derivatives import derivative_name, VARIANTS
        backend = _gallery_backend()
        rows = []
        for variant in VARIANTS:
            name = derivative_name(photo.file.name, variant)
            validate_gallery_record_name(name, photographer_id=photo.photographer_id,
                                         gallery_id=photo.gallery_id)
            key = f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/{name}" if backend == "b2" else name
            if backend == "b2":
                validate_gallery_record_key(key, photographer_id=photo.photographer_id,
                                            gallery_id=photo.gallery_id)
            rows.append(GalleryStorageDeletion(storage_backend=backend, object_key=key,
                        photographer_id=photo.photographer_id, gallery_id=photo.gallery_id))
    if not rows:
        return
    with transaction.atomic():
        GalleryStorageDeletion.objects.bulk_create(rows, ignore_conflicts=True)
        for row in rows:
            GalleryStorageDeletion.objects.filter(storage_backend=row.storage_backend,
                object_key=row.object_key, photographer_id=row.photographer_id,
                gallery_id=row.gallery_id).update(completed_at=None, attempts=0,
                    last_error="", last_attempt_at=None)
        dispatch_storage_cleanup_after_commit()


def _validate_deletion(deletion):
    key = deletion.object_key
    if deletion.storage_backend == GalleryStorageDeletion.Backend.B2:
        validate_gallery_object_key(key)
        name = key.split("/", 2)[2]
    else:
        name = validate_relative_gallery_name(key)
    if name.startswith("galleries/covers-v2/"):
        _cover_deletion_name(name, gallery_id=deletion.gallery_id,
                             photographer_id=deletion.photographer_id)
        if Gallery.objects.filter(pk=deletion.gallery_id).exists():
            raise SuspiciousFileOperation("Cannot delete cover for a retained gallery.")
    else:
        validate_gallery_record_name(name, photographer_id=deletion.photographer_id,
                                     gallery_id=deletion.gallery_id)
        # A stale or forged ledger row cannot authorize removal of a live original
        # or a derivative still shared by another original with the same stem.
        photos = GalleryPhoto.objects.filter(gallery_id=deletion.gallery_id)
        if "/variants/" in name:
            prefix, tail = name.split("/variants/", 1)
            stem = tail.rsplit("/", 1)[-1].removesuffix(".webp")
            if photos.filter(file__startswith=f"{prefix}/originals/{stem}.").exists():
                raise SuspiciousFileOperation("Derivative still belongs to a live photo.")
        if photos.filter(file=name).exists() or Gallery.objects.filter(
                pk=deletion.gallery_id, cover_image=name).exists():
            raise SuspiciousFileOperation("Cannot delete a referenced gallery object.")


def process_storage_deletions(*, limit=200, max_attempts=None):
    max_attempts = max_attempts or settings.GALLERY_STORAGE_DELETION_MAX_ATTEMPTS
    pending = GalleryStorageDeletion.objects.filter(
        completed_at__isnull=True, attempts__lt=max_attempts,
    )
    ids = list(pending.order_by("created_at", "pk").values_list("pk", flat=True)[:limit])
    completed = failed = 0
    for pk in ids:
        with transaction.atomic():
            deletion = pending.select_for_update().filter(pk=pk).first()
            if deletion is None:
                continue
            try:
                _validate_deletion(deletion)
                if deletion.storage_backend == GalleryStorageDeletion.Backend.B2:
                    delete_b2_object(key=deletion.object_key)
                else:
                    from django.core.files.storage import FileSystemStorage
                    FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT).delete(deletion.object_key)
            except Exception as exc:
                failed += 1
                deletion.attempts += 1
                deletion.last_error = type(exc).__name__[:1000]
                deletion.last_attempt_at = timezone.now()
                deletion.save(update_fields=["attempts", "last_error", "last_attempt_at"])
                logger.error("Storage deletion failed", extra={"error_type": type(exc).__name__})
                continue
            deletion.attempts += 1
            deletion.last_error = ""
            deletion.last_attempt_at = deletion.completed_at = timezone.now()
            deletion.save(update_fields=["attempts", "last_error", "last_attempt_at", "completed_at"])
            completed += 1
    exhausted = GalleryStorageDeletion.objects.filter(
        completed_at__isnull=True,
        attempts__gte=max_attempts,
    ).count()
    return {"completed": completed, "failed": failed, "exhausted": exhausted}

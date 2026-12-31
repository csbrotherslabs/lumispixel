from datetime import timedelta
import logging

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import GalleryMultipartUpload
from .multipart_uploads import abort as abort_multipart
from .object_keys import validate_gallery_record_key
from .storage_cleanup import process_storage_deletions

logger = logging.getLogger(__name__)


def cleanup_stale_multipart_uploads(*, now=None):
    """Abort stale B2 multipart sessions and release their reserved quota.

    A session is stale only after it has been inactive in LumisPixel for the
    configured recovery window. Failed B2 aborts remain active so a later run
    can retry them instead of silently releasing quota while storage still
    holds an unfinished multipart upload.
    """
    now = now or timezone.now()
    cutoff = now - timedelta(seconds=settings.B2_MULTIPART_STALE_AFTER_SECONDS)
    stale = GalleryMultipartUpload.objects.filter(
        Q(last_activity_at__lt=cutoff) | Q(last_activity_at__isnull=True, created_at__lt=cutoff),
        completed_at__isnull=True, aborted_at__isnull=True,
    )
    aborted = failed = 0
    for pk in stale.order_by("created_at").values_list("pk", flat=True).iterator(chunk_size=200):
        with transaction.atomic():
            # Recheck the predicate after acquiring the same row lock used by
            # completion, signing, resume and explicit abort.
            session = stale.select_for_update(of=("self",)).filter(pk=pk).first()
            if session is None:
                continue
            try:
                validate_gallery_record_key(session.object_key, photographer_id=session.photographer_id, gallery_id=session.gallery_id)
                abort_multipart(key=session.object_key, upload_id=session.upload_id)
            except Exception as exc:
                failed += 1
                logger.error("Could not abort stale multipart upload %s", session.pk, extra={"error_type": type(exc).__name__})
                continue
            session.aborted_at = now
            session.save(update_fields=["aborted_at"])
            aborted += 1
    return {"aborted": aborted, "failed": failed}


@shared_task(autoretry_for=(Exception,), retry_backoff=True, retry_backoff_max=300, retry_jitter=True, max_retries=5)
def cleanup_stale_gallery_multipart_uploads():
    return cleanup_stale_multipart_uploads()


@shared_task(autoretry_for=(Exception,), retry_backoff=True, retry_backoff_max=300, retry_jitter=True, max_retries=5)
def cleanup_gallery_storage_objects():
    result = process_storage_deletions()
    # A large gallery may span multiple bounded batches. Continue only
    # after a full successful batch; failed objects use periodic retries.
    if result["completed"] == 200 and result["failed"] == 0:
        cleanup_gallery_storage_objects.apply_async(retry=False)
    return result


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True,
             retry_backoff_max=600, retry_jitter=True, max_retries=5)
def generate_gallery_photo_derivatives(self, photo_id):
    """Idempotent background generation for an uploaded gallery photograph."""
    from .models import GalleryPhoto
    from .derivatives import generate_photo_derivatives
    from .card_derivatives import selected_card_photo
    from django.db.models import F
    photo = GalleryPhoto.objects.filter(pk=photo_id, status=GalleryPhoto.Status.COMPLETED, photographer_id=F("gallery__photographer_id"), gallery__deleted_at__isnull=True).first()
    if photo is None:
        return {"skipped": True}
    photo.owned_file_name()
    from .storage_cleanup import requeue_generated_variants_for_deleted_gallery
    try:
        cover = selected_card_photo(photo.gallery)
        return {"generated": generate_photo_derivatives(photo, include_card=bool(cover and cover.pk == photo.pk))}
    finally:
        requeue_generated_variants_for_deleted_gallery(photo=photo)

@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True,
             retry_backoff_max=600, retry_jitter=True, max_retries=5)
def generate_gallery_cover_derivatives(self, gallery_id):
    from .models import Gallery
    from .cover_derivatives import generate_cover_derivatives
    from .card_derivatives import selected_card_photo
    from .derivatives import generate_card_derivative
    gallery = Gallery.objects.filter(pk=gallery_id, deleted_at__isnull=True).first()
    if gallery is None:
        return {"generated": False}
    from .storage_cleanup import requeue_generated_variants_for_deleted_gallery
    if gallery.cover_image:
        try:
            return {"generated": generate_cover_derivatives(gallery)}
        finally:
            requeue_generated_variants_for_deleted_gallery(gallery=gallery)
    photo = selected_card_photo(gallery)
    if photo is None:
        return {"generated": False}
    photo.owned_file_name()
    try:
        return {"generated": generate_card_derivative(photo)}
    finally:
        requeue_generated_variants_for_deleted_gallery(photo=photo)


@shared_task
def reconcile_gallery_covers(after_id=0, through_id=None):
    """Bound each job and the scan horizon, even during concurrent uploads."""
    from .cover_audit import audit_batch, uploaded_covers
    if not getattr(settings, "GALLERY_COVER_RECONCILIATION_ENABLED", False):
        return {"disabled": True}
    covers = uploaded_covers()
    if through_id is None:
        through_id = covers.values_list("pk", flat=True).last() or 0
    batch = covers.filter(pk__gt=after_id, pk__lte=through_id)[:50]
    result = audit_batch(batch, enqueue=generate_gallery_cover_derivatives.delay)
    if result["checked"] == 50 and result["last_id"] < through_id:
        reconcile_gallery_covers.apply_async(args=(result["last_id"], through_id), expires=1800)
    return result

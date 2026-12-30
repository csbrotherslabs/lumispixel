"""Inspect uploaded covers in batches. Repair jobs re-read current gallery state."""
import logging

from .cover_derivatives import missing_cover_variants
from .storage import gallery_photo_storage

logger = logging.getLogger(__name__)


def audit_batch(galleries, *, enqueue=None, report=None):
    storage = gallery_photo_storage()
    counts = dict(checked=0, missing=0, queued=0, failed=0, last_id=0)
    for gallery in galleries:
        counts["checked"] += 1
        counts["last_id"] = gallery.pk
        try:
            missing = missing_cover_variants(gallery, storage)
            if not missing:
                continue
            counts["missing"] += 1
            if report:
                report(f"Gallery {gallery.pk} missing {', '.join(missing)}")
            if enqueue:
                enqueue(gallery.pk)
                counts["queued"] += 1
        except Exception as exc:
            counts["failed"] += 1
            logger.warning("Cover check or dispatch failed for gallery %s (%s)", gallery.pk, type(exc).__name__)
    return counts


def uploaded_covers():
    from .models import Gallery
    return (Gallery.objects.filter(deleted_at__isnull=True, cover_image__isnull=False)
            .exclude(cover_image="").only("pk", "cover_image").order_by("pk"))

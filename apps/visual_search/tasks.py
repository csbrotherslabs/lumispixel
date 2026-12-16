"""Consent-gated face indexing with stale-worker recovery and serialized writes."""
import logging
from uuid import uuid4
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from .connection_lifecycle import release_inference_connection
from django.utils import timezone

from apps.galleries.models import GalleryPhoto
from apps.ai_engine.telemetry import begin_attempt, finish_attempt
from .models import FaceIndexJob, GalleryFaceSearchPolicy, FaceDeletionReview

logger = logging.getLogger(__name__)


def _eligible(job):
    photo = job.photo
    return (
        photo.photographer_id == photo.gallery.photographer_id
        and not FaceDeletionReview.objects.filter(photo_id=photo.pk).exists()
        and settings.VISUAL_SEARCH_FACE_INDEXING_ENABLED
        and photo.status == GalleryPhoto.Status.COMPLETED
        and photo.gallery.deleted_at is None
        and photo.gallery.archived_at is None
        and bool(photo.file)
        and photo.file.name == job.source_key
        and GalleryFaceSearchPolicy.objects.filter(
            gallery_id=photo.gallery_id, processing_authorized=True
        ).exists()
    )


@shared_task(bind=True, max_retries=3)
def process_face_index_job(self, job_id):
    with transaction.atomic():
        job = (FaceIndexJob.objects.select_for_update()
               .select_related("photo__gallery").filter(pk=job_id).first())
        if not job or job.status != FaceIndexJob.Status.PENDING:
            return "not_pending"
        if not _eligible(job):
            job.status = FaceIndexJob.Status.CANCELLED
            job.finished_at = timezone.now()
            job.save(update_fields=["status", "finished_at", "updated_at"])
            return "cancelled"
        token = uuid4()
        job.claim_token = token
        job.status = FaceIndexJob.Status.PROCESSING
        job.attempts += 1
        job.started_at = timezone.now()
        job.save(update_fields=["status", "claim_token", "attempts", "started_at", "updated_at"])
        begin_attempt("face", job.pk, job.attempts)

    try:
        from .inference import extract_face_embeddings
        from .vector_store import replace_embeddings

        # The photo and gallery are already loaded; reconnect for the final locked write.
        release_inference_connection(job._state.db or "default")
        with job.photo.open_owned_file("rb") as stream:
            vectors = extract_face_embeddings(stream)

        with transaction.atomic():
            current = (FaceIndexJob.objects.select_for_update()
                       .select_related("photo__gallery").get(pk=job_id))
            if current.status != FaceIndexJob.Status.PROCESSING or current.claim_token != token:
                finish_attempt("face", job.pk, job.attempts, "interrupted")
                return "superseded"
            # Lock policy to serialize authorization changes with the vector write.
            policy = (GalleryFaceSearchPolicy.objects.select_for_update()
                      .filter(gallery_id=current.photo.gallery_id).first())
            if not policy or not policy.processing_authorized or not _eligible(current):
                current.status = FaceIndexJob.Status.CANCELLED
                current.finished_at = timezone.now()
                current.save(update_fields=["status", "finished_at", "updated_at"])
                finish_attempt("face", job.pk, job.attempts, "cancelled")
                return "cancelled"
            replace_embeddings(
                photo_id=current.photo_id,
                gallery_id=current.photo.gallery_id,
                photographer_id=current.photo.photographer_id,
                source_version=current.source_version,
                model_version=current.model_version,
                vectors=vectors,
            )
            current.status = FaceIndexJob.Status.COMPLETED
            current.finished_at = timezone.now()
            current.last_error = ""
            current.save(update_fields=["status", "finished_at", "last_error", "updated_at"])
            finish_attempt("face", job.pk, job.attempts, "completed")
        return {"faces": len(vectors)}
    except Exception as exc:
        logger.exception("Face index job %s failed", job_id)
        with transaction.atomic():
            current = FaceIndexJob.objects.select_for_update().filter(pk=job_id).first()
            if current and current.status == FaceIndexJob.Status.PROCESSING and current.claim_token == token:
                current.status = (FaceIndexJob.Status.PENDING if self.request.retries < self.max_retries
                                  else FaceIndexJob.Status.FAILED)
                current.claim_token = None
                current.last_error = str(exc)[:1000]
                current.save(update_fields=["status", "claim_token", "last_error", "updated_at"])
                finish_attempt("face", job.pk, job.attempts, "retry" if current.status == FaceIndexJob.Status.PENDING else "failed")
            else:
                finish_attempt("face", job.pk, job.attempts, "interrupted")
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=min(60 * (2 ** self.request.retries), 300))
        return "failed"


@shared_task
def reconcile_face_index():
    """Recover interrupted jobs and remove vectors without valid consent or photos."""
    if not settings.VISUAL_SEARCH_DATABASE_URL:
        return "not_configured"
    from .maintenance import reconcile
    return reconcile()


@shared_task
def process_vector_purge(purge_id):
    from .purges import execute_purge
    return execute_purge(purge_id)


@shared_task
def reconcile_vector_purges():
    from .purges import recover_and_dispatch_purges
    return recover_and_dispatch_purges()


@shared_task
def retry_pending_face_deletions():
    """Retry durable confirmed erasures; do not auto-close privacy requests."""
    from .models import FaceDeletionReview
    from .deletion_service import retry_confirmed_erasure
    pending = FaceDeletionReview.objects.filter(
        deleted_at__isnull=True,
    ).order_by("confirmed_at").values_list("pk", flat=True)[:100]
    results = {"completed": 0, "retry_required": 0}
    for review_id in pending:
        status = retry_confirmed_erasure(review_id)
        results[status] += 1
    return results

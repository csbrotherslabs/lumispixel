"""Semantic indexing is independently gated; jobs are idempotent and recoverable."""
import logging
from uuid import uuid4
from django.utils import timezone
from apps.ai_engine.telemetry import begin_attempt, finish_attempt
from celery import shared_task
from django.conf import settings
from django.db import transaction
from .connection_lifecycle import release_inference_connection
from apps.galleries.models import Gallery, GalleryPhoto
from .models import GallerySemanticSearchPolicy, SemanticIndexJob
from .semantic import semantic_enabled, embed_image, replace_photo, purge_gallery, purge_photo

logger = logging.getLogger(__name__)

def authorized(photo):
    return bool(
        photo.photographer_id == photo.gallery.photographer_id
        and semantic_enabled()
        and getattr(settings, "VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED", False)
        and photo.status == GalleryPhoto.Status.COMPLETED
        and photo.file
        and not photo.gallery.deleted_at
        and not photo.gallery.archived_at
        and GallerySemanticSearchPolicy.objects.filter(
            gallery_id=photo.gallery_id, processing_authorized=True
        ).exists()
    )

def schedule_semantic_photo(photo_id):
    if not semantic_enabled() or not getattr(settings, "VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED", False):
        return None
    photo = GalleryPhoto.objects.select_related("gallery").filter(pk=photo_id).first()
    if not photo or not authorized(photo):
        return None
    version = getattr(settings, "VISUAL_SEARCH_SEMANTIC_MODEL_VERSION", "clip-v1")
    job, _ = SemanticIndexJob.objects.get_or_create(
        photo=photo, model_version=version, source_key=photo.file.name,
    )
    if job.status != "completed":
        transaction.on_commit(lambda pk=job.pk: dispatch_semantic_job(pk))
    return job

def dispatch_semantic_job(job_id):
    try:
        index_semantic_photo.delay(job_id)
    except Exception:
        logger.exception("Semantic job %s remains recoverable", job_id)

@shared_task(bind=True, max_retries=5)
def index_semantic_photo(self, job_id):
    with transaction.atomic():
        job = SemanticIndexJob.objects.select_for_update().select_related("photo__gallery").filter(pk=job_id).first()
        if not job or job.status == "completed":
            return "already_completed"
        if not authorized(job.photo) or job.photo.file.name != job.source_key:
            if job.status == "processing":
                finish_attempt("semantic", job.pk, job.attempts, "interrupted")
            job.status = "cancelled"
            job.claim_token = None
            job.finished_at = timezone.now()
            job.save(update_fields=["status", "claim_token", "finished_at", "updated_at"])
            return "cancelled"
        token = uuid4()
        job.claim_token = token
        job.attempts += 1
        job.started_at = timezone.now()
        job.finished_at = None
        job.status = "processing"
        job.save(update_fields=["status", "claim_token", "attempts", "started_at", "finished_at", "updated_at"])
        begin_attempt("semantic", job.pk, job.attempts)
    try:
        release_inference_connection(job._state.db or "default")
        with job.photo.open_owned_file("rb") as stream:
            vector = embed_image(stream)
        # Preserve policy-first serialization with purge; lock and fence the current job.
        with transaction.atomic():
            policy = GallerySemanticSearchPolicy.objects.select_for_update().filter(gallery_id=job.photo.gallery_id).first()
            current = SemanticIndexJob.objects.select_for_update().select_related("photo__gallery").filter(pk=job_id).first()
            if not current or current.status != "processing" or current.claim_token != token:
                finish_attempt("semantic", job.pk, job.attempts, "interrupted")
                return "superseded"
            if not policy or not policy.processing_authorized or not authorized(current.photo) or current.photo.file.name != current.source_key:
                current.status = "cancelled"
            else:
                replace_photo(photo=current.photo, vector=vector)
                current.status = "completed"
            current.claim_token = None
            current.finished_at = timezone.now()
            current.save(update_fields=["status", "claim_token", "finished_at", "updated_at"])
            finish_attempt("semantic", job.pk, job.attempts, current.status)
        return "indexed" if current.status == "completed" else "cancelled"
    except Exception as exc:
        with transaction.atomic():
            current = SemanticIndexJob.objects.select_for_update().filter(pk=job_id).first()
            if not current or current.status != "processing" or current.claim_token != token:
                finish_attempt("semantic", job.pk, job.attempts, "interrupted")
                return "superseded"
            retry = self.request.retries < self.max_retries
            current.status = "pending" if retry else "failed"
            current.claim_token = None
            current.finished_at = None if retry else timezone.now()
            current.save(update_fields=["status", "claim_token", "finished_at", "updated_at"])
            finish_attempt("semantic", job.pk, job.attempts, "retry" if retry else "failed")
        if not retry:
            raise
        raise self.retry(exc=exc, countdown=min(60 * 2 ** self.request.retries, 3600))

@shared_task
def index_semantic_gallery(gallery_id):
    if not semantic_enabled() or not getattr(settings, "VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED", False):
        return "disabled"
    gallery = Gallery.objects.filter(pk=gallery_id, deleted_at__isnull=True, archived_at__isnull=True).first()
    if not gallery or not GallerySemanticSearchPolicy.objects.filter(gallery=gallery, processing_authorized=True).exists():
        return "unauthorized"
    count = 0
    for photo_id in GalleryPhoto.objects.filter(
        photographer_id=gallery.photographer_id, gallery=gallery, status=GalleryPhoto.Status.COMPLETED
    ).exclude(file="").values_list("pk", flat=True).iterator():
        if schedule_semantic_photo(photo_id):
            count += 1
    return count

@shared_task(bind=True, max_retries=5)
def purge_semantic_gallery(self, gallery_id):
    try:
        # A delayed purge must not erase a later explicit opt-in. Serialize with
        # both settings updates and in-flight embedding writes.
        with transaction.atomic():
            policy = GallerySemanticSearchPolicy.objects.select_for_update().filter(gallery_id=gallery_id).first()
            gallery = Gallery.objects.filter(pk=gallery_id, deleted_at__isnull=True, archived_at__isnull=True).first()
            if policy and policy.processing_authorized and gallery:
                return "reauthorized"
            purge_gallery(gallery_id)
            SemanticIndexJob.objects.filter(photo__gallery_id=gallery_id).exclude(status="cancelled").update(status="cancelled")
        return "purged"
    except Exception as exc:
        raise self.retry(exc=exc, countdown=min(60 * 2 ** self.request.retries, 3600))

@shared_task(bind=True, max_retries=5)
def purge_semantic_photo(self, photo_id):
    try:
        purge_photo(photo_id)
        SemanticIndexJob.objects.filter(photo_id=photo_id).exclude(status="cancelled").update(status="cancelled")
        return "purged"
    except Exception as exc:
        raise self.retry(exc=exc, countdown=min(60 * 2 ** self.request.retries, 3600))

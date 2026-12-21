"""Capability-gated, bounded read projections; never inspect Celery from a page."""
from datetime import timedelta

from django.conf import settings
from django.db.models import CharField, Count, F, Q
from django.db.models.functions import Cast
from django.http import Http404
from django.utils import timezone

from apps.ai_engine.models import AIJob, ProcessingAttempt, WorkerObservation
from apps.ai_engine.worker_observations import FRESHNESS_SECONDS
from apps.dashboard.tenant_integrity import consistent
from apps.galleries.models import Gallery, GalleryPhoto
from apps.visual_search.models import FaceIndexJob, SemanticIndexJob
from .pagination import window
from .data_projection import workspace_label

PIPELINES = (("gallery", "Gallery AI"), ("face", "Face indexing"), ("semantic", "Semantic indexing"))
STATUS = ("queued", "running", "completed", "failed", "cancelled")
QUEUE_AGE = timedelta(hours=1)


def job_source(pipeline):
    if pipeline == "gallery":
        qs = AIJob.objects.filter(photographer_id=F("gallery__photographer_id"),
            gallery_id__in=consistent(Gallery.objects.all()).values("pk"))
        return qs, "queued_at", "photographer_id", "gallery_id", "queued", "running"
    if pipeline not in ("face", "semantic"):
        raise Http404("Unknown processing pipeline")
    model = FaceIndexJob if pipeline == "face" else SemanticIndexJob
    qs = model.objects.filter(photo_id__in=consistent(GalleryPhoto.objects.all()).values("pk"),
        photo__gallery_id__in=consistent(Gallery.objects.all()).values("pk"))
    return qs, "created_at", "photo__photographer_id", "photo__gallery_id", "pending", "processing"


def pipeline_counts(pipeline, gallery_counts=None):
    if pipeline == "gallery" and gallery_counts is not None:
        counts = {s: gallery_counts.get(s + "_count", 0) for s in STATUS}
    else:
        qs, _, _, _, queued, running = job_source(pipeline)
        counts = qs.aggregate(**{s: Count("pk", filter=Q(status={"queued": queued, "running": running}.get(s, s))) for s in STATUS})
    return {"key": pipeline, "label": dict(PIPELINES)[pipeline], **counts}


def filters(request):
    pipeline = request.GET.get("pipeline", "gallery")
    status = request.GET.get("status", "")
    if pipeline not in dict(PIPELINES) or status not in ("", *STATUS):
        raise Http404("Unknown processing filter")
    return pipeline, status


def processing_rows(request, *, exceptions=False):
    pipeline, status = filters(request)
    qs, created, owner, gallery, queued, running = job_source(pipeline)
    now = timezone.now()
    stale = now - timedelta(seconds=settings.CELERY_TASK_TIME_LIMIT + 300)
    if exceptions:
        qs = qs.filter(Q(status="failed") | Q(status=queued, **{created + "__lt": now - QUEUE_AGE})
                       | Q(status=running, started_at__lt=stale) | Q(status=running, started_at__isnull=True))
    if status:
        qs = qs.filter(status={"queued": queued, "running": running}.get(status, status))
    q = request.GET.get("q", "").strip()[:160]
    if q:
        qs = qs.annotate(_owner=Cast(owner, CharField()), _gallery=Cast(gallery, CharField())).filter(
            Q(_owner__icontains=q) | Q(_gallery__icontains=q) | (Q(task_type__icontains=q) | Q(status__icontains=q) if pipeline == "gallery" else Q(status__icontains=q)))
    cols = ("pk", owner, gallery, "status", "attempts", created, "started_at") + (("task_type",) if pipeline == "gallery" else ())
    rows, nav = window(request, qs.values(*cols), ("-" + created, "-pk"), key="cursor_processing")
    result = []
    for row in rows:
        normalized = {queued: "queued", running: "running"}.get(row["status"], row["status"])
        label = "—"
        if normalized == "failed":
            label = "Processing failed"
        elif normalized == "queued" and row[created] < now - QUEUE_AGE:
            label = "Older queued record"
        elif normalized == "running" and row["started_at"] is None:
            label = "Start time unavailable"
        elif normalized == "running" and row["started_at"] < stale:
            label = "Potentially interrupted"
        result.append({"id": row["pk"], "workspace": workspace_label(row[owner]), "gallery": row[gallery],
            "status": normalized if normalized in STATUS else "unknown", "attempts": row["attempts"],
            "task": dict(AIJob.TaskType.choices).get(row.get("task_type"), dict(PIPELINES)[pipeline]),
            "created": row[created], "started": row["started_at"], "diagnostic": label})
    return {"processing_rows": result, "processing_nav": nav, "pipeline": pipeline, "status": status,
            "pipelines": PIPELINES, "statuses": STATUS}


def attempt_rows(request):
    pipeline, _ = filters(request)
    qs, _, owner, gallery, _, _ = job_source(pipeline)
    relation = {"gallery": "gallery_job", "face": "face_job", "semantic": "semantic_job"}[pipeline]
    q = request.GET.get("q", "").strip()[:160]
    if q:
        qs = qs.annotate(_owner=Cast(owner, CharField()), _gallery=Cast(gallery, CharField())).filter(
            Q(_owner__icontains=q) | Q(_gallery__icontains=q))
    job_filter = request.GET.get("job", "")
    if job_filter:
        if not job_filter.isascii() or not job_filter.isdigit() or len(job_filter) > 18 or int(job_filter) < 1:
            raise Http404("Unknown processing job")
        qs = qs.filter(pk=int(job_filter))
    attempts = ProcessingAttempt.objects.filter(**{relation + "_id__in": qs.values("pk")},
        started_at__gte=timezone.now() - timedelta(days=7))
    rows, nav = window(request, attempts.values("pk", relation + "_id", relation + "__status", "sequence", "outcome", "started_at", "ended_at"),
        ("-started_at", "-pk"), key="cursor_attempt")
    return {"attempt_rows": [{"job_id": row[relation + "_id"], "sequence": row["sequence"],
        "outcome": ("No longer running — end not observed" if row["outcome"] == "active" and row[relation + "__status"] not in ("running", "processing") else dict(ProcessingAttempt.Outcome.choices).get(row["outcome"], "Unknown")),
        "started": row["started_at"], "seconds": round((row["ended_at"]-row["started_at"]).total_seconds(), 2)
        if row["ended_at"] else None} for row in rows], "attempt_nav": nav,
        "pipeline": pipeline, "pipelines": PIPELINES, "job_filter": job_filter}


def worker_summary():
    row = WorkerObservation.objects.filter(pk=1).values("observed_at", "status", "responding_workers",
        "default_queue_workers", "visual_queue_workers", "dedicated_queues").first()
    if not row:
        return {"status": "Unavailable", "enabled": getattr(settings, "IW10_WORKER_OBSERVATION_ENABLED", False),
                "responding_workers": None, "default_queue_workers": None, "visual_queue_workers": None}
    row["status"] = ("Stale" if timezone.now() - row["observed_at"] > timedelta(seconds=FRESHNESS_SECONDS)
                     else "Observed" if row["status"] == "observed" else "Unavailable")
    row["enabled"] = getattr(settings, "IW10_WORKER_OBSERVATION_ENABLED", False)
    if not row["enabled"] and row["status"] == "Observed":
        row["status"] = "Collection disabled — last observation"
    return row

"""Bounded Celery control observation, called outside the request path."""
from celery import current_app
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import WorkerObservation

MAX_REPLIES = 100
FRESHNESS_SECONDS = 300


def summarize_replies(replies, dedicated):
    empty = {"status": "unavailable", "responding_workers": None,
             "default_queue_workers": None, "visual_queue_workers": None}
    if not isinstance(replies, dict) or not replies:
        return empty
    workers = [queues for queues in list(replies.values())[:MAX_REPLIES]
               if isinstance(queues, list) and all(isinstance(q, dict) for q in queues)]
    if not workers:
        return empty
    names = [{q.get("name") for q in queues if isinstance(q.get("name"), str)} for queues in workers]
    return {"status": "observed", "responding_workers": len(names),
            "default_queue_workers": sum("celery" in n for n in names),
            "visual_queue_workers": sum("visual_index" in n for n in names) if dedicated else None}


def collect_worker_observation():
    if not getattr(settings, "IW10_WORKER_OBSERVATION_ENABLED", False):
        return "disabled"
    observed_at = timezone.now()
    dedicated = settings.CELERY_DEDICATED_QUEUES_ENABLED
    try:
        replies = current_app.control.inspect(timeout=1.0, limit=MAX_REPLIES).active_queues()
    except Exception:
        replies = None
    values = summarize_replies(replies, dedicated)
    with transaction.atomic():
        row, created = WorkerObservation.objects.select_for_update().get_or_create(pk=1, defaults={
            "observed_at": observed_at, "dedicated_queues": dedicated, **values})
        if not created and row.observed_at < observed_at:
            WorkerObservation.objects.filter(pk=1).update(observed_at=observed_at, dedicated_queues=dedicated, **values)
    return values["status"]

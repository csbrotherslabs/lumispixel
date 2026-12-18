"""Internal intelligence background work; no request or caller parameters."""
from celery import shared_task


@shared_task(ignore_result=True)
def aggregate_intelligence():
    from .intelligence_aggregation import scheduled_capture
    return scheduled_capture()


@shared_task(ignore_result=True, soft_time_limit=10, time_limit=15)
def observe_ai_workers():
    from apps.ai_engine.worker_observations import collect_worker_observation
    return collect_worker_observation()


@shared_task(ignore_result=True, soft_time_limit=35, time_limit=45)
def monitor_system_health():
    from .monitoring_engine import tick
    from .monitoring_dependencies import record_dispatcher_heartbeat
    record_dispatcher_heartbeat()
    return tick()


@shared_task(ignore_result=True, soft_time_limit=35, time_limit=45)
def prune_system_health():
    from .monitoring_engine import prune
    return prune()


@shared_task(ignore_result=True, soft_time_limit=35, time_limit=45)
def process_system_incidents():
    from .incident_engine import escalate, dispatch_notices, reconcile_latest
    reconcile_latest()
    escalate()
    dispatch_notices()


@shared_task(ignore_result=True, soft_time_limit=45, time_limit=60)
def aggregate_system_reliability():
    from django.conf import settings
    if not settings.IW11_RELIABILITY_ENABLED:
        return {"status":"disabled"}
    from .reliability_history import capture, prune_rollups
    from django.db import transaction
    from django.utils import timezone
    from .models import MetricAggregationLease
    started = timezone.now()
    try:
        result = capture()
    except Exception:
        with transaction.atomic():
            lease = MetricAggregationLease.objects.select_for_update().get_or_create(key="iw11-reliability")[0]
            if not lease.last_success_at or lease.last_success_at < started:
                lease.last_error_code = "capture_failed"
                lease.save(update_fields=["last_error_code"])
        raise
    if result["status"] == "succeeded":
        prune_rollups()
    return result


@shared_task(ignore_result=True, soft_time_limit=50, time_limit=60)
def project_product_events():
    from .iw14_events import process_scheduled_batch
    return process_scheduled_batch()

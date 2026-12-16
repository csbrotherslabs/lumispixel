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
    result = capture()
    if result["status"] == "succeeded":
        prune_rollups()
    return result

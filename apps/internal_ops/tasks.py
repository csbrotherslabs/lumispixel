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

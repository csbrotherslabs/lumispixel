"""Internal intelligence background work; no request or caller parameters."""
from celery import shared_task


@shared_task(ignore_result=True)
def aggregate_intelligence():
    from .intelligence_aggregation import scheduled_capture
    return scheduled_capture()

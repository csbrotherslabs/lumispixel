import logging

from celery import shared_task
from django.utils import timezone

from .models import AutomationJob
from .services import execute, recover_stale_claims

logger = logging.getLogger(__name__)


@shared_task
def execute_job(job_id):
    return execute(job_id)


@shared_task
def scan_due_jobs():
    # PostgreSQL is the source of truth; repeated dispatch is safe.
    recover_stale_claims()
    ids = list(AutomationJob.objects.filter(
        status__in=[AutomationJob.Status.PENDING, AutomationJob.Status.RETRY],
        available_at__lte=timezone.now(),
    ).order_by("available_at", "pk").values_list("pk", flat=True)[:200])
    for job_id in ids:
        try:
            execute_job.delay(job_id)
        except Exception:
            logger.error("Platform automation dispatch deferred: %s", job_id)
            break  # avoid hammering a failed broker; the next scan recovers
    return len(ids)


@shared_task
def reconcile_jobs():
    from .reconciliation import reconcile
    from apps.dashboard.financial_automation import scan_booking_reminders
    result = reconcile()
    result['booking_reminders_queued'] = scan_booking_reminders()
    return result


@shared_task
def reconcile_support_notifications():
    from apps.internal_ops.support_notification_events import scan_due_events
    from apps.internal_ops.support_sla import scan_due_clocks
    scan_due_clocks()
    return scan_due_events()


@shared_task
def reconcile_operational_exceptions():
    from .exceptions import reconcile
    from .reconciliation_health import record, record_failure
    started = timezone.now()
    try:
        result = reconcile()
    except Exception:
        record_failure("exceptions", started)
        raise
    record("exceptions", started, "completed")
    return result

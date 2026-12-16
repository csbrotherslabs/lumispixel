import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .email_delivery import deliver_email
from .models import EmailDelivery

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=5)
def deliver_transactional_email(self, delivery_id):
    try:
        return deliver_email(delivery_id)
    except Exception as exc:
        delivery = EmailDelivery.objects.filter(pk=delivery_id).first()
        # Only the claiming worker may classify its own attempt. Unexpected
        # interruptions are handled by the stale-claim reconciler.
        if not delivery or delivery.status != EmailDelivery.Status.RETRY:
            logger.error("Transactional email %s stopped automatic retries", delivery_id)
            return False
        countdown = max(1, int((delivery.next_attempt_at - timezone.now()).total_seconds())) if delivery.next_attempt_at else 60
        logger.warning("Transactional email %s transiently failed; retry in %ss", delivery_id, countdown)
        # Do not put SMTP response bytes or raw recipient data into task results.
        raise self.retry(exc=RuntimeError(type(exc).__name__), countdown=countdown)


@shared_task
def reconcile_pending_transactional_emails(limit=100):
    from apps.automation.reconciliation_health import record, record_failure
    started = timezone.now()
    try:
        count, healthy = _reconcile_pending_transactional_emails(limit, started)
    except Exception:
        record_failure("email", started)
        raise
    record("email", started, "completed" if healthy else "degraded")
    return count


def _reconcile_pending_transactional_emails(limit, now):
    from django.core.cache import cache
    cache.set('email:reconcile:last_started', now.isoformat(), timeout=86400)
    healthy = True
    from django.conf import settings
    stale_before = now - timedelta(seconds=max(3600, settings.CELERY_TASK_TIME_LIMIT + 300))
    from django.db import transaction
    from django.db.models import Q
    from .models import EmailAttempt
    with transaction.atomic():
        stale = list(EmailDelivery.objects.select_for_update(skip_locked=True).filter(
            status=EmailDelivery.Status.SENDING).filter(
                Q(last_attempt_at__lt=stale_before) | Q(last_attempt_at__isnull=True, created_at__lt=stale_before)).order_by("pk")[:limit])
        for row in stale:
            row.status = EmailDelivery.Status.UNCERTAIN
            row.last_error = "WorkerOutcomeUnknown"
            row.failure_kind = EmailDelivery.FailureKind.UNKNOWN
            row.next_attempt_at = None
            row.save(update_fields=["status", "last_error", "failure_kind", "next_attempt_at"])
            EmailAttempt.objects.filter(delivery=row, number=row.attempt_count, finished_at__isnull=True).update(
                finished_at=now, outcome="uncertain", error_code="WorkerOutcomeUnknown")
    from .provider_reconciliation import reconcile_provider_events
    try:
        reconcile_provider_events(limit=limit)
        from .provider_lookup import poll_provider
        poll_provider()
    except Exception:
        healthy = False
        logger.exception("Provider evidence reconciliation failed")
    from .lifecycle import purge_sensitive_payloads
    EmailDelivery.objects.filter(status__in=[EmailDelivery.Status.PENDING, EmailDelivery.Status.RETRY], expires_at__lte=now).update(status=EmailDelivery.Status.EXPIRED, last_error="ExpiredBeforeDispatch", next_attempt_at=None)
    purge_sensitive_payloads()
    from .retention import purge_old_terminal_payloads
    purge_old_terminal_payloads(limit=limit)
    from django.db.models.functions import Coalesce
    ids = list(EmailDelivery.objects.filter(status__in=(EmailDelivery.Status.PENDING, EmailDelivery.Status.RETRY))
        .filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
        .annotate(eligible_at=Coalesce("next_attempt_at", "created_at"))
        .order_by("eligible_at", "pk").values_list("pk", flat=True)[:limit])
    for delivery_id in dict.fromkeys(ids):
        try:
            deliver_transactional_email.delay(delivery_id)
        except Exception:
            healthy = False
            logger.exception("Could not enqueue recoverable transactional email %s", delivery_id)
    cache.set('email:reconcile:last_finished', timezone.now().isoformat(), timeout=86400)
    cache.set('email:reconcile:last_result', 'completed' if healthy else 'degraded', timeout=86400)
    return len(set(ids)), healthy


@shared_task(autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def scan_notification_reminders():
    from .reminders import scan_reminders
    scan_reminders()


@shared_task
def reconcile_professional_assignment_events(limit=100):
    from django.conf import settings
    from django.utils.dateparse import parse_datetime
    from apps.dashboard.assignment_reconciliation import run_scheduled_reconciliation
    if not getattr(settings, "ASSIGNMENT_RECONCILIATION_ENABLED", False):
        return {"enabled": False}
    since = parse_datetime(getattr(settings, "ASSIGNMENT_RECONCILIATION_START", ""))
    if not since or timezone.is_naive(since):
        raise ValueError("Assignment recovery requires a verified aware cutover timestamp.")
    try:
        result = run_scheduled_reconciliation(since=since, limit=limit)
    except Exception as exc:
        logger.error("Assignment reconciliation failed", extra={"error_type": type(exc).__name__})
        raise RuntimeError("Assignment reconciliation failed; inspect recovery status.") from None
    logger.info("Assignment reconciliation completed: %s", result)
    return result

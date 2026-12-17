"""Read-only obligation evidence. No producer, transport or retry side effects."""
from datetime import timedelta
from django.db.models import Q, F
from django.utils import timezone

from .models import AutomationJob


def sources():
    from apps.workflows.models import AutomationExecution
    from apps.internal_ops.models import SupportNotificationEvent
    from apps.notifications.models import EmailIntent, EmailDelivery
    from apps.notifications.business_reconciliation import missing_email_queries
    grace = timezone.now() - timedelta(minutes=15)
    result = {
        "platform": (AutomationJob.objects.all(), Q(status="failed") | Q(status__in=["pending", "retry"], available_at__lt=grace) |
                     Q(status__in=["pending", "retry"], attempts__gte=F("max_attempts"))),
        "workflow": (AutomationExecution.objects.all(), Q(status="failed") | Q(status="queued", queued_at__lt=grace) |
                     Q(status="retry", available_at__lt=grace) | Q(status__in=["queued", "retry"], attempts__gte=F("max_attempts"))),
        "support": (SupportNotificationEvent.objects.all(), Q(status="failed") | Q(status__in=["pending", "retry"], available_at__lt=grace) |
                     Q(status__in=["pending", "retry"], attempts__gte=F("max_attempts"))),
        "email_intent": (EmailIntent.objects.all(), Q(delivery__isnull=True, cancelled_at__isnull=True, created_at__lt=grace)),
        "email_delivery": (EmailDelivery.objects.all(), Q(status__in=["uncertain", "dead", "failed"]) |
                           Q(status="retry", last_error__in=["PayloadDecryptionFailed", "ProviderConfigurationError", "DevRecipientPolicyBlocked"]) |
                           (Q(status__in=["pending", "retry"], created_at__lt=grace) &
                            (Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lt=grace)))),
    }
    for kind, qs in missing_email_queries(include_evidenced=True).items():
        result["business." + kind] = (qs, Q(has_email=False))
    return result


def assess(source, row, now=None):
    """Return (finding code or None, evidence disposition).

    None is not a resolution unless the evidence disposition explicitly clears
    the condition. Missing source or disabled cohort remains unavailable.
    """
    now = now or timezone.now()
    grace = now - timedelta(minutes=15)
    if row is None:
        return None, "unavailable"
    if source.startswith("business."):
        return (None, "outbox_recorded") if row.has_email else ("missing_business_email", "observed")
    if source == "email_intent":
        if row.cancelled_at:
            return None, "obligation_cancelled"
        if row.delivery_id:
            return None, "outbox_recorded"
        if row.created_at < grace:
            return "missing_email_intent_delivery", "observed"
        return None, "pending"
    if source == "email_delivery":
        if row.status == "uncertain":
            return "submission_uncertain", "observed"
        if row.status in ("dead", "failed"):
            return ("recipient_suppressed" if row.last_error == "RecipientSuppressed" else "submission_failed"), "observed"
        if row.status == "sent":
            return None, "transport_accepted"
        if row.status in ("cancelled", "expired"):
            return None, "submission_" + row.status
        if row.status == "retry" and row.last_error in ("PayloadDecryptionFailed", "ProviderConfigurationError", "DevRecipientPolicyBlocked"):
            return "submission_blocked", "observed"
        if row.status in ("pending", "retry") and row.created_at < grace and (row.next_attempt_at is None or row.next_attempt_at < grace):
            return "submission_overdue", "observed"
        return None, "pending"
    if row.status == "failed":
        error = row.error if source == "workflow" else row.error_code
        if error == "LegacyExecutionOutcomeUnknown":
            return "execution_uncertain", "observed"
        return "execution_failed", "observed"
    if (source == "support" and row.status == "queued") or row.status == "succeeded":
        return None, "execution_committed"
    if row.status in ("skipped", "superseded"):
        return None, "execution_not_required"
    if row.status in ("pending", "retry", "queued"):
        if row.attempts >= row.max_attempts:
            return "execution_budget_exhausted", "observed"
        due = row.available_at or (row.queued_at if source == "workflow" else None)
        if due and due < grace:
            return "execution_overdue", "observed"
    return None, "pending"


CLEAR_EVIDENCE = frozenset({"outbox_recorded", "obligation_cancelled", "transport_accepted",
    "submission_cancelled", "submission_expired", "execution_committed", "execution_not_required"})

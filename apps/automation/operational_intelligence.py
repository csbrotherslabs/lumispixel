"""Aggregate durable source evidence; called only by trusted metric collectors.

Counts are grouped by source and observation grain. No raw diagnostic fields,
recipient identities, provider IDs or business record identifiers are returned.
"""
from datetime import timedelta
from decimal import Decimal
from django.db.models import Count, Q, F, Sum, ExpressionWrapper, DurationField
from django.utils import timezone

from .execution_contracts import stale_claim_age
from .models import AutomationJob, AutomationAttempt, OperationalException, ExceptionScanCursor


def _counts(qs, **predicates):
    return qs.order_by().aggregate(**{key: Count("pk", filter=predicate) for key, predicate in predicates.items()})


def _cohort(qs, field, period):
    return qs.filter(**{field + "__gte": period.start, field + "__lt": period.end})


def automation_stock(now=None):
    from apps.workflows.models import AutomationExecution
    from apps.internal_ops.models import SupportNotificationEvent
    from .obligations import sources
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=15)
    stale = now - stale_claim_age()
    jobs = AutomationJob.objects.filter(status__in=("pending", "retry", "running", "failed"))
    workflows = AutomationExecution.objects.filter(status__in=("queued", "retry", "running", "failed"))
    support = SupportNotificationEvent.objects.filter(status__in=("pending", "retry", "failed"))
    ambiguous = Q(status="failed", error="LegacyExecutionOutcomeUnknown")
    due = Q(available_at__lt=cutoff) | Q(available_at__isnull=True, queued_at__lt=cutoff)
    active = OperationalException.objects.filter(status__in=("open", "acknowledged"))
    result = _counts(jobs, failed=Q(status="failed"),
        overdue=Q(status__in=("pending", "retry"), available_at__lt=cutoff),
        platform_pending=Q(status="pending"), platform_retry=Q(status="retry"),
        platform_running=Q(status="running"), platform_stale=Q(status="running", claimed_at__lt=stale))
    result.update(_counts(workflows,
        workflow_pending=Q(status="queued"), workflow_retry=Q(status="retry"),
        workflow_running=Q(status="running"), workflow_failed=Q(status="failed") & ~ambiguous,
        workflow_uncertain=ambiguous, workflow_overdue=Q(status__in=("queued", "retry")) & due,
        workflow_stale=Q(status="running", started_at__lt=stale)))
    result.update(_counts(support,
        support_pending=Q(status="pending"), support_retry=Q(status="retry"),
        support_failed=Q(status="failed"), support_overdue=Q(status__in=("pending", "retry"), available_at__lt=cutoff)))
    result.update(active.aggregate(exceptions_active=Count("pk"),
        exceptions_unavailable=Count("pk", filter=Q(evidence="unavailable")),
        exceptions_unassigned=Count("pk", filter=Q(assigned_to_id__isnull=True))))
    configured = tuple(sources())
    result.update(exception_sources_expected=len(configured),
        exception_sources_complete=ExceptionScanCursor.objects.filter(source__in=configured,
            last_completed_at__gte=now-timedelta(hours=1), last_completed_at__lte=now).count())
    return result


def attempt_counts(model, period, outcomes):
    """Two indexed half-open time cohorts; reject negative-duration finishes."""
    starts = _cohort(model.objects.all(), "started_at", period).count()
    ends = _cohort(model.objects.filter(finished_at__gte=F("started_at")), "finished_at", period)
    elapsed = ExpressionWrapper(F("finished_at")-F("started_at"), output_field=DurationField())
    result = ends.order_by().aggregate(attempt_ends=Count("pk"), duration=Sum(elapsed), **{
        "attempt_" + label: Count("pk", filter=Q(outcome=outcome))
        for label, outcome in outcomes.items()})
    duration = result.pop("duration") or timedelta(0)
    total = Decimal(duration.days * 86400 + duration.seconds) + Decimal(duration.microseconds)/1000000
    return {"attempt_starts": starts, "attempt_total_seconds": total, **result}


def automation_flow(period):
    from apps.workflows.models import WorkflowAttempt
    from apps.internal_ops.models import SupportNotificationEvent
    result = {}
    for prefix, model in (("platform", AutomationAttempt), ("workflow", WorkflowAttempt)):
        values = attempt_counts(model, period, {
            "succeeded": "succeeded", "failed": "failed", "retry": "retry", "interrupted": "interrupted"})
        result.update({prefix + "_" + key: value for key, value in values.items()})
    support = _cohort(SupportNotificationEvent.objects.filter(finished_at__gte=F("created_at")), "finished_at", period)
    result.update(_counts(support, support_committed=Q(status="queued"), support_superseded=Q(status="superseded")))
    return result


def email_stock(now=None):
    from apps.notifications.models import EmailDelivery, EmailRecipientSuppression
    from apps.notifications.intents import missing_intents
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=15)
    rows = EmailDelivery.objects.filter(status__in=("pending", "retry", "sending", "uncertain", "dead", "failed"))
    dead, uncertain = Q(status__in=("dead", "failed")), Q(status="uncertain")
    result = _counts(rows, dead=dead, uncertain=uncertain, exceptions=dead | uncertain,
        overdue=Q(status__in=("pending", "retry"), created_at__lt=cutoff) &
                (Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lt=cutoff)),
        queued=Q(status="pending"), sending=Q(status="sending"), retrying=Q(status="retry"),
        blocked=Q(status="retry", last_error__in=("PayloadDecryptionFailed", "ProviderConfigurationError", "DevRecipientPolicyBlocked")))
    result.update(missing_intents=missing_intents(now).count(),
        active_suppressions=EmailRecipientSuppression.objects.filter(active=True).count())
    return result


def email_flow(period):
    from apps.notifications.models import EmailAttempt, BrevoEmailEvent
    result = attempt_counts(EmailAttempt, period, dict(sent="sent", uncertain="uncertain", dead="dead", retry="retry"))
    events = _cohort(BrevoEmailEvent.objects.all(), "received_at", period)
    result.update(events.order_by().aggregate(events_received=Count("pk"),
        events_unmatched=Count("pk", filter=Q(delivery_id__isnull=True))))
    return result

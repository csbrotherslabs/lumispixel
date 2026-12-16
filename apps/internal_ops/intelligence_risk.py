"""IW5.8 permission-scoped exceptions; never run infrastructure probes."""
from datetime import timedelta
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.utils import timezone
from apps.automation.monitoring import snapshot as automation_snapshot
from apps.automation.email_monitoring import delivery_rows
from apps.notifications.models import EmailDelivery
from .access import can_view_system
from .approval_permissions import visible_approvals
from .record_permissions import visible_system_alerts
from .audit_permissions import visible_audit_events
from .models import ApprovalRequest, SystemAlert, InternalAuditEvent
from .intelligence_contracts import Reading, authorize, fresh_actor, require_elapsed_period
from .intelligence_resources import percent


def _system_readings(actor, period=None):
    rows = (SystemAlert.objects.all() if actor is None else visible_system_alerts(actor)).order_by()
    active = ~Q(status=SystemAlert.Status.RESOLVED)
    data = rows.aggregate(active=Count("pk", filter=active),
        critical=Count("pk", filter=active & Q(severity=SystemAlert.Severity.CRITICAL)),
        warning=Count("pk", filter=active & Q(severity=SystemAlert.Severity.WARNING)))
    from .reliability_history import executive_readings
    return tuple(Reading("system."+k,v) for k,v in data.items()) + executive_readings(actor,period)


def system_readings(user):
    actor = fresh_actor(user)
    if not can_view_system(actor):
        raise PermissionDenied
    return _system_readings(actor)


def _approval_readings(actor):
    data = (ApprovalRequest.objects.all() if actor is None else visible_approvals(actor)).aggregate(
        pending=Count("pk",filter=Q(status=ApprovalRequest.Status.PENDING)),
        approved_resource=Count("pk",filter=Q(status=ApprovalRequest.Status.APPROVED,
            kind__in=(ApprovalRequest.Kind.AI_CREDITS,ApprovalRequest.Kind.PLAN_OVERRIDE),
            target_type="photographer_profile")))
    return tuple(Reading("approval."+k,v) for k,v in data.items())


def approval_readings(user):
    return _approval_readings(fresh_actor(user))


def _automation_readings():
    data=automation_snapshot()
    return tuple(Reading("automation."+k,data[k]) for k in ("failed","overdue"))


def automation_readings(user):
    authorize(user,"automation.failed")
    return _automation_readings()


def _email_readings(period):
    now=timezone.now()
    rows=EmailDelivery.objects.order_by()
    dead=Q(status__in=("dead","failed"))
    uncertain=Q(status="uncertain")
    cutoff=now-timedelta(minutes=15)
    data=rows.aggregate(dead=Count("pk",filter=dead),uncertain=Count("pk",filter=uncertain),
        exceptions=Count("pk",filter=dead|uncertain),
        overdue=Count("pk",filter=Q(status__in=("pending","retry"),created_at__lt=cutoff)
            & (Q(next_attempt_at__isnull=True)|Q(next_attempt_at__lt=cutoff))))
    # Reuse the existing provider-evidence annotations, then enforce exact
    # half-open bounds. The helper accepts fractional days through timedelta.
    days=(period.end-period.start).total_seconds()/86400
    cohort=delivery_rows(days,now=period.end).filter(created_at__gte=period.start,created_at__lt=period.end)
    accepted=Q(status="sent")
    provider=accepted & Q(current_message_id__isnull=False)
    data.update(cohort.aggregate(
        accepted=Count("pk",filter=accepted),
        provider_accepted=Count("pk",filter=provider),
        provider_delivered=Count("pk",filter=provider & Q(has_delivery=True)),
        financial_accepted=Count("pk",filter=accepted & (
            Q(lifecycle_kind="invoice.email",lifecycle_context__purpose="issue") |
            Q(lifecycle_kind="payment.receipt")))))
    return tuple(Reading("email."+k,v) for k,v in data.items()) + (
        percent("email.delivery_rate",data["provider_delivered"],data["provider_accepted"]),)


def email_readings(user,period):
    authorize(user,"email.dead")
    return _email_readings(require_elapsed_period(period))


def audit_activity(user,period):
    """Live only: current audit visibility cannot safely share global history."""
    actor=fresh_actor(user)
    require_elapsed_period(period)
    return visible_audit_events(actor,InternalAuditEvent.objects.all()).filter(
        created_at__gte=period.start,created_at__lt=period.end).count()

"""IW5.8 permission-scoped exceptions; never run infrastructure probes."""
from decimal import Decimal
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from apps.automation.email_monitoring import delivery_rows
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


def _mean_attempt_duration(key, total, count):
    return Reading(key, (Decimal(total)/count).quantize(Decimal("0.000001")) if count else None,
                   status="measured" if count else "unavailable")


def _automation_readings(period=None):
    from apps.automation.operational_intelligence import automation_stock, automation_flow
    readings = [Reading("automation."+k,v) for k,v in automation_stock().items()]
    if period is not None:
        flow = automation_flow(period)
        readings.extend(Reading("automation."+k,v) for k,v in flow.items())
        for prefix in ("platform", "workflow"):
            readings.append(percent("automation."+prefix+"_attempt_success_rate",
                flow[prefix+"_attempt_succeeded"], flow[prefix+"_attempt_ends"]))
            readings.append(_mean_attempt_duration("automation."+prefix+"_attempt_seconds",
                flow[prefix+"_attempt_total_seconds"], flow[prefix+"_attempt_ends"]))
    return tuple(readings)


def automation_readings(user):
    authorize(user,"automation.failed")
    return _automation_readings()


def _email_readings(period):
    from apps.automation.operational_intelligence import email_stock, email_flow
    data = email_stock()
    data.update(email_flow(period))
    # Reuse the existing provider-evidence annotations, then enforce exact
    # half-open bounds. The helper accepts fractional days through timedelta.
    days=(period.end-period.start).total_seconds()/86400
    cohort=delivery_rows(days,now=period.end).filter(created_at__gte=period.start,created_at__lt=period.end)
    accepted=Q(status="sent")
    provider=accepted & Q(current_message_id__isnull=False)
    data.update(cohort.aggregate(
        created=Count("pk"),
        partial_delivery=Count("pk",filter=Q(delivered_count__gt=0,has_delivery=False)),
        provider_failure=Count("pk",filter=Q(has_failure=True)),
        complaint=Count("pk",filter=Q(has_complaint=True)),
        accepted=Count("pk",filter=accepted),
        provider_accepted=Count("pk",filter=provider),
        provider_delivered=Count("pk",filter=provider & Q(has_delivery=True)),
        financial_accepted=Count("pk",filter=accepted & (
            Q(lifecycle_kind="invoice.email",lifecycle_context__purpose="issue") |
            Q(lifecycle_kind="payment.receipt")))))
    return tuple(Reading("email."+k,v) for k,v in data.items()) + (
        percent("email.delivery_rate",data["provider_delivered"],data["provider_accepted"]),
        _mean_attempt_duration("email.attempt_seconds",data["attempt_total_seconds"],data["attempt_ends"]))


def email_readings(user,period):
    authorize(user,"email.dead")
    return _email_readings(require_elapsed_period(period))


def audit_activity(user,period):
    """Live only: current audit visibility cannot safely share global history."""
    actor=fresh_actor(user)
    require_elapsed_period(period)
    return visible_audit_events(actor,InternalAuditEvent.objects.all()).filter(
        created_at__gte=period.start,created_at__lt=period.end).count()

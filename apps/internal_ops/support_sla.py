"""Prospective, opt-in elapsed-time SLA clocks. No default commitments.

All clock mutations run while the owning ticket is locked (or newly inserted).
The existing notification event ledger owns retries; the scanner never sends mail.
"""
from datetime import timedelta
import logging

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from .employee_services import _lock_provisioning
from .intelligence_contracts import fresh_actor
from .models import InternalAuditEvent, SupportSLAPolicy as Policy, SupportSLAClock as Clock, SupportTicket
from .support_notification_events import record_event

FINAL = ("resolved", "closed")
logger = logging.getLogger(__name__)


@transaction.atomic
def configure_policy(user, *, priority, response_minutes, resolution_minutes, warning_minutes, restart_on_reopen, reason, confirmed):
    _lock_provisioning()
    actor = fresh_actor(user)
    if not actor.is_superuser:
        raise PermissionDenied
    if (priority not in SupportTicket.Priority.values or not confirmed or not isinstance(restart_on_reopen, bool)
            or not all(type(v) is int for v in (response_minutes, resolution_minutes, warning_minutes))
            or not 0 < warning_minutes < response_minutes <= resolution_minutes <= 525600
            or not reason.strip() or len(reason) > 500):
        raise ValidationError("Supply approved targets, warning lead time, reopening rule and approval evidence.")
    previous = Policy.objects.filter(priority=priority).order_by("-version").first()
    Policy.objects.filter(priority=priority, is_active=True).update(is_active=False)
    policy = Policy.objects.create(priority=priority, version=(previous.version+1 if previous else 1),
        response_minutes=response_minutes, resolution_minutes=resolution_minutes, warning_minutes=warning_minutes,
        restart_on_reopen=restart_on_reopen, approved_by=actor, approval_reason=reason.strip(), is_active=True)
    InternalAuditEvent.objects.create(actor=getattr(actor,"employee_profile",None), category="support",
        action="support.sla.policy.activated", target_type="support_sla_policy", target_id=str(policy.pk),
        summary="Activated approved support SLA policy", reason=reason.strip(), metadata={"version":policy.version})
    return policy


@transaction.atomic
def deactivate_policy(user, priority, reason, expected_version):
    _lock_provisioning()
    actor = fresh_actor(user)
    if not actor.is_superuser:
        raise PermissionDenied
    if priority not in SupportTicket.Priority.values or not reason.strip() or len(reason)>500:
        raise ValidationError("Provide a valid priority and deactivation reason.")
    policy = Policy.objects.filter(priority=priority,is_active=True).first()
    if not policy or str(policy.version) != str(expected_version):
        raise ValidationError("Policy changed. Reload the active policy and try again.")
    if policy:
        Policy.objects.filter(pk=policy.pk).update(is_active=False)
        InternalAuditEvent.objects.create(actor=getattr(actor,"employee_profile",None),category="support",
            action="support.sla.policy.deactivated",target_type="support_sla_policy",target_id=str(policy.pk),
            summary="Deactivated support SLA policy for new tickets",reason=reason.strip())


def _clock(ticket, policy, kind, cycle, start, *, original_deadline=None):
    minutes = policy.response_minutes if kind == Clock.Kind.RESPONSE else policy.resolution_minutes
    deadline = original_deadline or start + timedelta(minutes=minutes)
    warning = deadline - timedelta(minutes=policy.warning_minutes)
    # Retained deadlines reuse the original start so a reopened overdue cycle
    # remains overdue without falsifying a new, later deadline.
    return Clock.objects.create(ticket=ticket,policy=policy,kind=kind,cycle=cycle,
        started_at=start,deadline=deadline,warning_at=warning,next_check_at=warning)


def initialize(ticket):
    policy = Policy.objects.filter(priority=ticket.priority,is_active=True).first()
    if not policy:
        return
    _clock(ticket,policy,Clock.Kind.RESPONSE,1,ticket.created_at)
    _clock(ticket,policy,Clock.Kind.RESOLUTION,1,ticket.created_at)


def _finish(clock, at):
    clock.completed_at = at
    clock.next_check_at = None
    if at > clock.deadline and clock.breached_at is None:
        clock.breached_at = clock.deadline
    clock.save(update_fields=["completed_at","next_check_at","breached_at"])


def staff_replied(ticket, at):
    clock = ticket.sla_clocks.filter(kind=Clock.Kind.RESPONSE,completed_at__isnull=True,cancelled_at__isnull=True).first()
    if clock:
        _finish(clock,at)


def status_changed(ticket, before, at):
    if before == ticket.status:
        return
    if ticket.status in FINAL and before not in FINAL:
        clock = ticket.sla_clocks.filter(kind=Clock.Kind.RESOLUTION,completed_at__isnull=True,cancelled_at__isnull=True).first()
        if clock:
            _finish(clock,at)
        # A final ticket without a public reply has no observed response. Retain
        # the cancelled obligation separately, never report it as compliant.
        ticket.sla_clocks.filter(kind=Clock.Kind.RESPONSE,completed_at__isnull=True,cancelled_at__isnull=True).update(
            cancelled_at=at,next_check_at=None)
    elif before == "resolved" and ticket.status not in FINAL:
        previous = ticket.sla_clocks.filter(kind=Clock.Kind.RESOLUTION).select_related("policy").order_by("-cycle").first()
        if previous:
            policy = previous.policy
            _clock(ticket,policy,Clock.Kind.RESOLUTION,previous.cycle+1,
                at if policy.restart_on_reopen else previous.started_at,
                original_deadline=None if policy.restart_on_reopen else previous.deadline)
        # Resume an unobserved first response against its original deadline.
        response = ticket.sla_clocks.filter(kind=Clock.Kind.RESPONSE,completed_at__isnull=True,cancelled_at__isnull=False).first()
        if response:
            response.cancelled_at = None
            response.next_check_at = (None if response.breached_at else response.deadline if response.warned_at else response.warning_at)
            response.save(update_fields=["cancelled_at","next_check_at"])


def clock_label(clock, now):
    if clock.cancelled_at:
        return "Cancelled · no response observed"
    if clock.completed_at:
        return "Met" if clock.completed_at <= clock.deadline else "Missed"
    if now >= clock.deadline:
        return "Breached"
    if now >= clock.warning_at:
        return "Approaching breach"
    return "Within target"


def ticket_clocks(ticket):
    result = []
    for kind in Clock.Kind.values:
        clock = ticket.sla_clocks.filter(kind=kind).select_related("policy").order_by("-cycle").first()
        if clock:
            result.append(dict(label=clock.get_kind_display(),deadline=clock.deadline,status=clock_label(clock,timezone.now()),
                               cycle=clock.cycle,version=clock.policy.version,priority=clock.policy.get_priority_display()))
    return result


def scoped_clocks(scope):
    return Clock.objects.filter(ticket_id__in=scope.order_by().values("pk"))


def summary(scope, now):
    clocks = scoped_clocks(scope)
    open_clocks = clocks.exclude(ticket__status__in=FINAL).filter(completed_at__isnull=True,cancelled_at__isnull=True)
    measured = clocks.filter(completed_at__isnull=False).aggregate(total=Count("pk"),met=Count("pk",filter=Q(completed_at__lte=F("deadline"))))
    return dict(configured=clocks.exists(), approaching=open_clocks.filter(warning_at__lte=now,deadline__gt=now).values("ticket_id").distinct().count(),
                breached=open_clocks.filter(deadline__lte=now).values("ticket_id").distinct().count(),
                completed=measured["total"], met=measured["met"],
                cancelled=clocks.filter(cancelled_at__isnull=False).count(),
                compliance=round(100*measured["met"]/measured["total"],1) if measured["total"] else None)


@transaction.atomic
def advance_clock(clock_id, now):
    candidate = Clock.objects.filter(pk=clock_id).values("ticket_id").first()
    if not candidate:
        return False
    ticket = SupportTicket.objects.select_for_update().filter(pk=candidate["ticket_id"]).first()
    if not ticket:
        return False
    clock = Clock.objects.filter(pk=clock_id,next_check_at__lte=now,completed_at__isnull=True,cancelled_at__isnull=True).first()
    if not clock:
        return False
    if ticket.status in FINAL:
        # Legacy/out-of-band final states must not produce new escalations.
        clock.next_check_at = None
        clock.save(update_fields=["next_check_at"])
        return False
    if now >= clock.deadline:
        clock.breached_at = clock.breached_at or clock.deadline
        clock.next_check_at = None
        stage = "breach"
    else:
        clock.warned_at = now
        clock.next_check_at = clock.deadline
        stage = "warning"
    clock.save(update_fields=["warned_at","breached_at","next_check_at"])
    record_event(ticket,"sla_escalation",clock_id=clock.pk,stage=stage)
    InternalAuditEvent.objects.create(category="support",action="support.sla."+stage,target_type="support_ticket",
        target_id=ticket.reference,summary="Support SLA threshold reached",metadata={"clock_id":clock.pk})
    return True


def scan_due_clocks():
    now = timezone.now()
    ids = list(Clock.objects.filter(next_check_at__lte=now,completed_at__isnull=True,cancelled_at__isnull=True)
               .order_by("next_check_at","pk").values_list("pk",flat=True)[:100])
    processed = 0
    for pk in ids:
        try:
            processed += advance_clock(pk,now)
        except Exception:
            logger.exception("Support SLA clock %s deferred",pk)
    return processed


def event_current(ticket, context):
    clock = ticket.sla_clocks.filter(pk=context.get("clock_id"),completed_at__isnull=True,cancelled_at__isnull=True).first()
    if not clock or ticket.status in FINAL:
        return False
    if context.get("stage") == "warning":
        return clock.warned_at is not None and timezone.now() < clock.deadline
    return context.get("stage") == "breach" and clock.breached_at is not None

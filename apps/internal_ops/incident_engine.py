"""Transactional, evidence-driven incident lifecycle and durable inbox delivery."""
from datetime import timedelta
import logging

from django.db import transaction
from celery.exceptions import SoftTimeLimitExceeded
from .monitoring_db import bounded_transaction, database_budget
from django.utils import timezone

from .incident_policies import POLICIES, ESCALATION_MINUTES, classify
from .monitoring_contracts import display_status, registry, safe_metrics
from .models import (DependencyHealthState, EmployeeProfile, IncidentEvent, IncidentNotification,
    InternalAuditEvent, MaintenanceWindow, MonitoringAlertState, SystemAlert, SystemIncident)

logger = logging.getLogger(__name__)


def event(incident, kind, now, *, observation=None, actor=None, detail="", notify=False):
    row = IncidentEvent.objects.create(incident=incident, kind=kind, created_at=now, actor=actor,
        evidence_id=observation.pk if observation else None,
        evidence_at=(observation.source_observed_at or observation.observed_at) if observation else None, detail=detail)
    if notify:
        IncidentNotification.objects.create(incident=incident, event=row, kind=kind, due_at=now)
    return row


def locked_state(key):
    return MonitoringAlertState.objects.select_for_update().get_or_create(dependency=key)[0]


def _alert(contract, severity, now):
    alert, created = SystemAlert.objects.select_for_update().get_or_create(key=contract.key, defaults={
        "component": contract.component, "title": contract.label + " condition",
        "message": "Review current monitoring evidence.", "severity": severity})
    if not created:
        if alert.status == "resolved":
            alert.status = "open"
            alert.acknowledged_at = alert.acknowledged_by = None
        alert.resolved_at = alert.resolved_by = None
        alert.severity = severity
        alert.save(update_fields=["status", "acknowledged_at", "acknowledged_by", "resolved_at",
                                  "resolved_by", "severity", "last_seen_at"])
    return alert


@transaction.atomic
def evaluate(contract, observation, *, now=None):
    policy = POLICIES.get(contract.key)
    if not policy:
        return
    now = now or timezone.now()
    state = locked_state(contract.key)
    stamp = observation.source_observed_at or observation.observed_at
    if state.last_sample_at and stamp <= state.last_sample_at:
        return
    if state.policy_version != policy.version or (state.last_sample_at and
            stamp-state.last_sample_at > timedelta(seconds=contract.freshness)):
        state.failure_count = state.recovery_count = 0
        state.first_failure_at = None
    state.policy_version = policy.version
    state.last_sample_at, state.last_observation_id = stamp, observation.pk
    status = display_status(contract, observation, now)
    classification = classify(policy, status, safe_metrics(contract, observation.metrics))
    incident = SystemIncident.objects.select_for_update().filter(dependency=contract.key, closed_at__isnull=True).first()
    if classification == "failure":
        if not state.failure_count:
            state.first_failure_at = stamp
        state.failure_count = min(state.failure_count+1, policy.failure_samples)
        state.recovery_count = 0
        if state.failure_count >= policy.failure_samples:
            alert = _alert(contract, "critical" if policy.severity in ("sev1", "sev2") else "warning", now)
            if incident is None:
                incident = SystemIncident.objects.create(dependency=contract.key, alert=alert, severity=policy.severity,
                    policy_version=policy.version, detected_at=now, response_started_at=now, first_failure_at=state.first_failure_at)
                event(incident, "detected", now, observation=observation, notify=True)
            elif incident.status in ("recovery_verification", "resolved"):
                # A relapse before close is the same incident. Start a new
                # acknowledgement and recovery cycle without losing events.
                incident.status = "detected"
                incident.recovered_at = incident.resolved_at = incident.acknowledged_at = incident.escalated_at = None
                incident.response_started_at = now
                incident.save(update_fields=["status", "recovered_at", "resolved_at", "acknowledged_at", "escalated_at", "response_started_at"])
                event(incident, "relapsed", now, observation=observation, notify=True)
    elif classification == "recovery":
        state.failure_count = 0
        state.first_failure_at = None
        state.recovery_count = min(state.recovery_count+1, policy.recovery_samples)
        if state.recovery_count >= policy.recovery_samples:
            SystemAlert.objects.filter(key=contract.key).exclude(status="resolved").update(
                status="resolved", resolved_at=now, resolved_by=None, last_seen_at=now)
            if incident and incident.status not in ("recovery_verification", "resolved"):
                incident.status = "recovery_verification"
                incident.recovered_at = now
                incident.save(update_fields=["status", "recovered_at"])
                event(incident, "recovery_verified", now, observation=observation, notify=True)
    else:
        # Missing, stale or neutral evidence interrupts the consecutive sample
        # streak but cannot resolve an active failure.
        state.failure_count = state.recovery_count = 0
        state.first_failure_at = None
    state.save()


def maintenance_end(key, now):
    return MaintenanceWindow.objects.filter(dependency=key, cancelled_at__isnull=True,
        starts_at__lte=now, ends_at__gt=now).order_by("-ends_at").values_list("ends_at", flat=True).first()


def _audit(actor, action, target, key, pk):
    InternalAuditEvent.objects.create(actor=actor, category="system", action=action,
        target_type=target, target_id=str(pk), summary="Governed infrastructure operation",
        metadata={"alert_key": key})


def fresh_identity(user):
    from django.contrib.auth import get_user_model
    from django.core.exceptions import PermissionDenied
    current = get_user_model().objects.filter(pk=user.pk,is_active=True).select_related(
        "employee_profile","employee_profile__department","employee_profile__role").first()
    if current is None:
        raise PermissionDenied("Active employee required.")
    return current,getattr(current,"employee_profile",None)


def _authorized(user, actor, capability, key):
    from .access import has_capability, can_view_system_key
    from django.core.exceptions import PermissionDenied
    if not has_capability(user, capability, actor) or not can_view_system_key(user, key, actor):
        raise PermissionDenied("Incident operation access required.")


@bounded_transaction()
def transition(user, actor, incident_id, action, assignee_id=None):
    from django.shortcuts import get_object_or_404
    from .access import Capability, eligible_employee, can_view_system_key
    from .incident_permissions import visible_incidents
    user,actor = fresh_identity(user)
    candidate = get_object_or_404(visible_incidents(user, actor).only("dependency"), pk=incident_id)
    locked_state(candidate.dependency)
    incident = get_object_or_404(visible_incidents(user, actor).select_for_update(), pk=incident_id)
    user,actor = fresh_identity(user)
    _authorized(user, actor, Capability.SYSTEM_INCIDENT_MANAGE, incident.dependency)
    now = timezone.now()
    if incident.status == "closed":
        raise ValueError("Closed incidents cannot be changed.")
    if action == "assign":
        if type(assignee_id) is not int or not 0 < assignee_id <= 2**63-1:
            raise ValueError("Invalid assignee.")
        _authorized(user, actor, Capability.SYSTEM_INCIDENT_ASSIGN, incident.dependency)
        assignee = EmployeeProfile.objects.select_related("user", "role", "department").filter(pk=assignee_id).first()
        if not eligible_employee(assignee) or not can_view_system_key(assignee.user, incident.dependency, assignee):
            raise ValueError("Assignee is not eligible for this incident.")
        if incident.assignee_id == assignee.pk:
            return incident
        incident.assignee = assignee
        incident.save(update_fields=["assignee"])
    else:
        allowed = {"acknowledge": ("detected",), "investigate": ("acknowledged", "mitigating"),
                   "mitigate": ("investigating",), "resolve": ("recovery_verification",), "close": ("resolved",)}
        if incident.status not in allowed.get(action, ()):
            raise ValueError("Invalid incident transition.")
        if action in ("resolve", "close"):
            _authorized(user, actor, Capability.SYSTEM_INCIDENT_RESOLVE, incident.dependency)
            # Do not trust a historical recovery after new bad/stale evidence.
            c = next(c for c in registry() if c.key == incident.dependency)
            latest = DependencyHealthState.objects.filter(pk=c.key).select_related("observation").first()
            policy_state = MonitoringAlertState.objects.filter(pk=c.key).first()
            if policy_state is None or latest is None or policy_state.last_observation_id != latest.observation_id or policy_state.policy_version != POLICIES[c.key].version or policy_state.recovery_count < POLICIES[c.key].recovery_samples or classify(POLICIES[c.key], display_status(c, latest.observation, now),
                    safe_metrics(c, latest.observation.metrics)) != "recovery":
                raise ValueError("Fresh recovery evidence is required.")
        incident.status = {"acknowledge":"acknowledged", "investigate":"investigating",
            "mitigate":"mitigating", "resolve":"resolved", "close":"closed"}[action]
        if action == "acknowledge":
            incident.acknowledged_at = now
            SystemAlert.objects.filter(pk=incident.alert_id, status="open").update(status="acknowledged", acknowledged_at=now, acknowledged_by=actor)
        elif action == "resolve":
            incident.resolved_at = now
        elif action == "close":
            incident.closed_at = now
        incident.save(update_fields=["status", "acknowledged_at", "resolved_at", "closed_at"])
    event(incident, action, now, actor=actor, notify=action == "assign")
    _audit(actor, "internal.system.incident."+action, "system_incident", incident.dependency, incident.pk)
    return incident


@bounded_transaction()
def create_maintenance(user, actor, key, start, end, reason):
    from .access import Capability
    user,actor = fresh_identity(user)
    _authorized(user, actor, Capability.SYSTEM_MAINTENANCE_MANAGE, key)
    now = timezone.now()
    if key not in POLICIES or not start or not end or timezone.is_naive(start) or timezone.is_naive(end):
        raise ValueError("Invalid maintenance window.")
    if not now <= start < end <= start+timedelta(hours=24) or start > now+timedelta(days=30):
        raise ValueError("Maintenance must be scheduled within 30 days and last at most 24 hours.")
    if reason not in ("planned_change", "provider_maintenance", "investigation"):
        raise ValueError("Invalid maintenance reason.")
    locked_state(key)
    user,actor = fresh_identity(user)
    _authorized(user, actor, Capability.SYSTEM_MAINTENANCE_MANAGE, key)
    if MaintenanceWindow.objects.filter(dependency=key, cancelled_at__isnull=True, starts_at__lt=end, ends_at__gt=start).exists():
        raise ValueError("Maintenance windows may not overlap.")
    window = MaintenanceWindow.objects.create(dependency=key, starts_at=start, ends_at=end, reason=reason, created_by=actor)
    _audit(actor, "internal.system.maintenance.create", "system_maintenance", key, window.pk)
    return window


@bounded_transaction()
def cancel_maintenance(user, actor, window_id):
    from django.shortcuts import get_object_or_404
    from .access import Capability
    from .incident_permissions import visible_maintenance
    user,actor = fresh_identity(user)
    candidate = get_object_or_404(visible_maintenance(user, actor).only("dependency"), pk=window_id)
    locked_state(candidate.dependency)
    window = get_object_or_404(visible_maintenance(user, actor).select_for_update(), pk=window_id)
    user,actor = fresh_identity(user)
    _authorized(user, actor, Capability.SYSTEM_MAINTENANCE_MANAGE, window.dependency)
    if window.cancelled_at is not None or window.ends_at <= timezone.now():
        raise ValueError("Maintenance is no longer active or scheduled.")
    window.cancelled_at = timezone.now()
    window.save(update_fields=["cancelled_at"])
    _audit(actor, "internal.system.maintenance.cancel", "system_maintenance", window.dependency, window.pk)
    # A deferred notice becomes eligible immediately; other windows are rechecked at dispatch.
    IncidentNotification.objects.filter(incident__dependency=window.dependency, status="pending").update(due_at=timezone.now())


def escalate(now=None, limit=100):
    now = now or timezone.now()
    if not 1 <= limit <= 100:
        raise ValueError("Invalid escalation limit")
    ids = []
    for severity, minutes in ESCALATION_MINUTES.items():
        ids.extend(SystemIncident.objects.filter(status="detected", severity=severity,
            response_started_at__lte=now-timedelta(minutes=minutes), escalated_at__isnull=True)
            .order_by("response_started_at", "pk").values_list("pk", flat=True)[:limit])
    for pk in ids[:limit]:
        with transaction.atomic(), database_budget(statement_ms=5000,lock_ms=2000):
            incident = SystemIncident.objects.select_for_update().get(pk=pk)
            if incident.status == "detected" and incident.escalated_at is None and incident.response_started_at <= now-timedelta(minutes=ESCALATION_MINUTES[incident.severity]):
                incident.escalated_at = now
                incident.save(update_fields=["escalated_at"])
                event(incident, "escalated", now, notify=True)


@bounded_transaction()
def deliver_notice(pk, now):
    from .access import eligible_employee, can_view_system_key
    from apps.notifications.services import notify_user
    # Same lock order as transition and evaluation: incident then notice.
    candidate = IncidentNotification.objects.filter(pk=pk).values("incident_id", "incident__dependency").first()
    if candidate is None:
        return
    locked_state(candidate["incident__dependency"])
    incident = SystemIncident.objects.select_for_update().get(pk=candidate["incident_id"])
    notice = IncidentNotification.objects.select_for_update().get(pk=pk)
    if notice.status != "pending" or notice.due_at > now:
        return
    if (notice.kind == "recovery_verified" and incident.status not in ("recovery_verification", "resolved", "closed")) or (notice.kind == "assign" and incident.events.filter(kind="assign", pk__gt=notice.event_id).exists()) or (notice.kind in ("detected", "relapsed", "escalated", "assign") and
            incident.status in ("recovery_verification", "resolved", "closed")) or (
            notice.kind == "escalated" and incident.status != "detected") or (notice.kind in ("detected", "relapsed", "escalated") and notice.event.created_at < incident.response_started_at):
        notice.status, notice.finished_at = "cancelled", now
        notice.save(update_fields=["status", "finished_at"])
        return
    end = maintenance_end(incident.dependency, now)
    if end:
        notice.due_at = end
        notice.save(update_fields=["due_at"])
        return
    departments = ["engineering", "executive"] if notice.kind == "escalated" or incident.severity == "sev1" else ["engineering"]
    recipients = EmployeeProfile.objects.filter(status="active", department__code__in=departments,
        user__is_active=True).select_related("user", "role", "department")
    if notice.kind == "assign":
        recipients = EmployeeProfile.objects.filter(pk=incident.assignee_id).select_related("user", "role", "department")
    # A fixed safety ceiling prevents a single event from exhausting the worker.
    # Never silently mark a partial fan-out as sent.
    candidates = list(recipients.order_by("pk")[:501])
    if len(candidates) > 500:
        raise ValueError("Incident recipient fan-out exceeds safety budget")
    count = 0
    for employee in candidates:
        if eligible_employee(employee) and can_view_system_key(employee.user, incident.dependency, employee):
            notify_user(recipient=employee.user, title="Infrastructure incident update",
                message="Review the authorized incident timeline in System Monitor.",
                action_url="/internal/system/", action_label="Review incident",
                metadata={"system_alert_id": incident.alert_id, "system_alert_key": incident.dependency})
            count += 1
    notice.attempts += 1
    notice.recipient_count = count
    if count:
        notice.status, notice.finished_at = "sent", now
    elif notice.attempts >= 5:
        notice.status, notice.finished_at = "failed", now
    else:
        notice.due_at = now+timedelta(minutes=5)
    notice.save()


def dispatch_notices(now=None, limit=100):
    now = now or timezone.now()
    if not 1 <= limit <= 100:
        raise ValueError("Invalid notification limit")
    ids = list(IncidentNotification.objects.filter(status="pending", due_at__lte=now)
        .order_by("due_at", "pk").values_list("pk", flat=True)[:limit])
    for pk in ids:
        try:
            deliver_notice(pk, now)
        except SoftTimeLimitExceeded:
            raise
        except Exception:
            logger.warning("IW11 incident notification delivery failed")
            with transaction.atomic():
                notice = IncidentNotification.objects.select_for_update().filter(pk=pk, status="pending").first()
                if notice and notice.due_at <= now:
                    notice.attempts += 1
                    if notice.attempts >= 5:
                        notice.status, notice.finished_at = "failed", now
                    else:
                        notice.due_at = now+timedelta(minutes=5)
                    notice.save(update_fields=["attempts", "status", "finished_at", "due_at"])


def reconcile_latest():
    """Retry any failed internal evaluation from the current bounded projection.

    Do not invent gaps or reinterpret historical outage replays as current incidents.
    """
    contracts = {c.key:c for c in registry() if c.key in POLICIES}
    # Re-read the projection only after taking the same lock used by publishers.
    from django.db.models import OuterRef, Subquery, Q, F
    policy_ids = MonitoringAlertState.objects.filter(pk=OuterRef("dependency")).values("last_observation_id")[:1]
    pending = DependencyHealthState.objects.filter(dependency__in=contracts).annotate(
        evaluated=Subquery(policy_ids)).filter(Q(evaluated__isnull=True) | ~Q(evaluated=F("observation_id")))
    for key in pending.order_by("dependency").values_list("dependency",flat=True):
        with transaction.atomic(), database_budget(statement_ms=5000,lock_ms=2000):
            state = locked_state(key)
            row = DependencyHealthState.objects.filter(pk=key).select_related("observation").first()
            if row is not None and state.last_observation_id != row.observation_id:
                stamp = row.observation.source_observed_at or row.observation.observed_at
                if state.last_sample_at is None or stamp > state.last_sample_at:
                    evaluate(contracts[key], row.observation)

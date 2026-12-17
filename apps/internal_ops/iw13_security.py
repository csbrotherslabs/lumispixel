"""Operational observations and governed investigations, never automatic enforcement."""
import logging
from datetime import timedelta, timezone as utc_timezone

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .iw13_access import DOMAINS, active_identity, permits, scoped_records
from .iw13_models import RemediationAction, SecurityIncident as Incident, SecurityObservation as Observation
from .iw13_services import _audit, _lock_identities, _locked_case, _preflight, _uuid, open_case

logger = logging.getLogger(__name__)
DOMAIN = DOMAINS["security"]


def observe(kind):
    """Best-effort, opt-in, max one persisted row per minute/category.

    Cache coalesces noisy ingress; the database uniqueness constraint remains
    authoritative across workers. No request/subject inputs, no external effects.
    Failure is not an auth denial or a successful observation.
    """
    if not settings.IW13_SECURITY_OBSERVATIONS_ENABLED or kind not in Observation.Kind.values:
        return
    minute = timezone.now().astimezone(utc_timezone.utc).replace(second=0, microsecond=0)
    key = f"iw13:observation:{kind}:{minute.isoformat()}"
    try:
        if cache.add(key, True, 120):
            try:
                with transaction.atomic():
                    Observation.objects.get_or_create(kind=kind, minute=minute)
            except Exception:
                cache.delete(key)
                raise
    except Exception:
        # Never emit user-provided data or break a login/media response.
        logger.warning("IW13 observation unavailable")


def observe_privileged_login(user):
    if not settings.IW13_SECURITY_OBSERVATIONS_ENABLED:
        return
    try:
        if user.is_staff or user.is_superuser or hasattr(user, "employee_profile"):
            observe("privileged_login")
    except Exception:
        logger.warning("IW13 privileged login observation unavailable")


def visible_observations(actor):
    """Bounded recent intake plus observations linked to reachable incidents."""
    current = active_identity(actor)
    if not permits(current, DOMAIN.read):
        return Observation.objects.none()
    return Observation.objects.filter(minute__gte=timezone.now() - timedelta(days=7)).filter(
        Q(incident__isnull=True) | Q(incident__in=scoped_records(current, DOMAIN))
    ).order_by("-minute", "-id")


def incident_observations(actor, case_id):
    current = active_identity(actor)
    return Observation.objects.filter(incident_id=_uuid(case_id), incident__in=scoped_records(current, DOMAIN)).order_by("-minute", "-id")


@transaction.atomic
def promote_observation(actor, observation_id):
    """Create one suspected incident, or return an already reachable one."""
    _preflight(actor, DOMAIN.read, DOMAIN.manage)
    current = _lock_identities(actor)
    if not permits(current, DOMAIN.read, DOMAIN.manage):
        raise PermissionDenied("Observation unavailable.")
    row = Observation.objects.select_for_update().filter(pk=_uuid(observation_id),
        minute__gte=timezone.now() - timedelta(days=7)).first()
    if row is None:
        raise PermissionDenied("Observation unavailable.")
    if row.incident_id:
        return _locked_case(current, DOMAIN, row.incident_id, DOMAIN.manage)
    kind = Incident.Kind.MEDIA if row.kind.startswith("media_") else Incident.Kind.ACCOUNT
    case = open_case(current, "security", kind)
    row.incident = case
    row.save(update_fields=["incident"])
    _audit(current, "security", case, "observation_link", observation_id=str(row.pk))
    return case


@transaction.atomic
def advance_incident(actor, case_id, *, expected_revision, operation, severity=None, disposition=None):
    """Revision-checked investigation, referral and independent closure.

    No transition confirms compromise, executes an approval or changes an
    account/media entitlement. Approved review is not executed remediation.
    """
    _preflight(actor, DOMAIN.read, DOMAIN.manage)
    current = _lock_identities(actor)
    row = _locked_case(current, DOMAIN, case_id, DOMAIN.manage)
    if type(expected_revision) is not int or expected_revision != row.revision:
        raise ValueError("Incident changed; reload before continuing.")
    status = Incident.Status
    now = timezone.now()
    if operation == "acknowledge" and row.status == status.OPEN:
        if severity not in Incident.Severity.values or severity == Incident.Severity.UNASSESSED:
            raise ValueError("Assess severity before investigation.")
        row.status, row.severity, row.acknowledged_at = status.INVESTIGATING, severity, now
    elif operation == "escalate" and row.status == status.INVESTIGATING:
        if severity not in (Incident.Severity.HIGH, Incident.Severity.CRITICAL):
            raise ValueError("Escalation requires high or critical assessed severity.")
        row.status, row.severity = status.ESCALATED, severity
    elif operation == "record_review" and row.status in (status.INVESTIGATING, status.ESCALATED):
        from .approval_validation import has_review_evidence
        from .iw13_approvals import _approval_matches
        proposals = RemediationAction.objects.filter(security_incident=row, case_revision=row.revision,
            approval__status="approved").select_related("approval")
        approved = next((a for a in proposals if _approval_matches(a, a.approval)
            and a.approval.requester_user_id != a.approval.reviewed_by_user_id
            and (row.kind != Incident.Kind.MEDIA or a.kind == RemediationAction.Kind.MEDIA_REVIEW)
            and (row.kind != Incident.Kind.ACCOUNT or a.kind == RemediationAction.Kind.ACCOUNT_REVIEW)
            and has_review_evidence(a.approval)), None)
        if approved is None:
            raise PermissionDenied("Independent review evidence unavailable.")
        row.reviewed_remediation, row.status = approved, status.REVIEWED
    elif operation == "resolve" and row.status in (status.INVESTIGATING, status.ESCALATED, status.REVIEWED):
        if disposition not in Incident.Disposition.values:
            raise ValueError("Choose a supported investigation disposition.")
        if disposition == Incident.Disposition.REFERRED and row.status != status.REVIEWED:
            raise PermissionDenied("Referral requires independent review evidence.")
        if disposition == Incident.Disposition.NOT_SUBSTANTIATED and not (
                row.observations.exists() or _has_evidence(row, current)):
            raise ValueError("Investigation requires available evidence.")
        row.status, row.disposition, row.resolved_at, row.resolved_by = status.RESOLVED, disposition, now, current
    elif operation == "close" and row.status == status.RESOLVED:
        if not current.is_superuser or not row.resolved_by_id or row.resolved_by_id == current.pk:
            raise PermissionDenied("Independent administrator review required.")
        row.status, row.closed_at = status.CLOSED, now
    else:
        raise ValueError("Invalid investigation transition.")
    row.revision += 1
    row.save(update_fields=["status", "severity", "disposition", "acknowledged_at", "resolved_at",
                            "resolved_by", "closed_at", "reviewed_remediation", "revision", "updated_at"])
    _audit(current, "security", row, "transition", operation=operation, status=row.status, severity=row.severity)
    return row


def _has_evidence(row, current):
    from .iw13_models import EvidenceReference
    from .iw13_services import _source
    ids = EvidenceReference.objects.filter(security_incident=row, source_event__isnull=False).values_list("source_event_id", flat=True)[:100]
    return any(_source(current, identifier) is not None for identifier in ids)

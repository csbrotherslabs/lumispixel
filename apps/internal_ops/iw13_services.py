"""Restricted IW13 foundation commands; no external effects or enforcement."""
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction

from .access import Capability, eligible_employee
from .iw13_access import (AUDIT_ACTIONS, DOMAINS, active_identity, case_for_reference,
                          domain_for, permits, scoped_records)
from .iw13_models import EvidenceReference, RemediationAction
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()


def _uuid(value):
    if not isinstance(value, UUID):
        raise PermissionDenied("Case operation unavailable.")
    return value


def _lock_identities(actor, *other_ids):
    """Same provisioning lock/order as governed employee/customer mutations.

    Lock role/department rows too, so revocation via ordinary row updates
    serializes with the command. SQLite offers functional testing only.
    """
    from .employee_services import _lock_provisioning
    if not getattr(actor, "is_authenticated", False) or not getattr(actor, "pk", None):
        raise PermissionDenied("Case operation unavailable.")
    _lock_provisioning()
    ids = {actor.pk, *other_ids}
    users = list(User.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    if len(users) != len(ids):
        raise PermissionDenied("Case operation unavailable.")
    profiles = list(EmployeeProfile.objects.select_for_update().filter(user_id__in=ids).order_by("pk"))
    list(InternalRole.objects.select_for_update().filter(pk__in={p.role_id for p in profiles if p.role_id})
         .order_by("pk").values_list("pk", flat=True))
    list(Department.objects.select_for_update().filter(pk__in={p.department_id for p in profiles if p.department_id})
         .order_by("pk").values_list("pk", flat=True))
    current = active_identity(actor)
    if current is None:
        raise PermissionDenied("Case operation unavailable.")
    return current


def _preflight(actor, *caps):
    current = active_identity(actor)
    if not permits(current, *caps):
        raise PermissionDenied("Case operation unavailable.")
    return current


def _locked_case(current, domain, case_id, *caps):
    if not permits(current, domain.read, *caps):
        raise PermissionDenied("Case operation unavailable.")
    row = scoped_records(current, domain).select_for_update().filter(pk=_uuid(case_id)).first()
    if row is None:
        raise PermissionDenied("Case operation unavailable.")
    return row


def _audit(current, name, case, action, **metadata):
    from .governance import record_audit
    return record_audit(actor=getattr(current, "employee_profile", None), category="security",
                        action=f"iw13.{name}.{action}", target_type=DOMAINS[name].target,
                        target_id=case.pk.hex, summary=AUDIT_ACTIONS[action],
                        metadata={"actor_user_id": str(current.pk), **metadata})


@transaction.atomic
def open_case(actor, name, kind):
    """Create only a classified intake shell; not a confirmed incident/request."""
    domain = domain_for(name)
    _preflight(actor, domain.read, domain.manage)
    current = _lock_identities(actor)
    if not permits(current, domain.read, domain.manage):
        raise PermissionDenied("Case operation unavailable.")
    if not isinstance(kind, str) or kind not in domain.model.Kind.values:
        raise ValueError("Invalid case classification.")
    row = domain.model.objects.create(kind=kind, opened_by=current,
        assigned_to=None if current.is_superuser else current.employee_profile)
    _audit(current, name, row, "open")
    return row


@transaction.atomic
def assign_case(actor, name, case_id, *, assignee_id, expected_revision):
    """Superuser-only assignment in Batch A; no self-service scope expansion."""
    domain = domain_for(name)
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Invalid case revision.")
    if assignee_id is not None and (type(assignee_id) is not int or not 0 < assignee_id < 2**63):
        raise ValueError("Invalid employee identifier.")
    # Authorize before resolving arbitrary employee identifiers.
    current = active_identity(actor)
    if not permits(current, Capability.IW13_CASE_ASSIGN):
        raise PermissionDenied("Case operation unavailable.")
    candidate = None if assignee_id is None else EmployeeProfile.objects.filter(pk=assignee_id).values("user_id").first()
    if assignee_id is not None and candidate is None:
        raise PermissionDenied("Case operation unavailable.")
    current = _lock_identities(actor, *([candidate["user_id"]] if candidate else []))
    row = _locked_case(current, domain, case_id, Capability.IW13_CASE_ASSIGN)
    if row.revision != expected_revision:
        raise ValueError("Case changed; reload before assigning.")
    if row.status in ("resolved", "closed", "reviewed"):
        raise ValueError("Reviewed or resolved investigations cannot be reassigned.")
    if candidate:
        person = EmployeeProfile.objects.select_related("user", "role", "department").filter(
            pk=assignee_id, user_id=candidate["user_id"]).first()
        if not eligible_employee(person) or not permits(person.user, domain.read, domain.manage):
            raise PermissionDenied("Case operation unavailable.")
    if row.assigned_to_id != assignee_id:
        row.assigned_to_id = assignee_id
        row.revision += 1
        row.save(update_fields=["assigned_to", "revision", "updated_at"])
        _audit(current, name, row, "assign")
    return row


def _source(current, event_id):
    from django.contrib.auth.models import AnonymousUser
    from .audit_permissions import known_event_condition, visible_audit_events
    from .iw13_access import scope_remediation_audit
    if type(event_id) is not int or not 0 < event_id < 2**63:
        raise PermissionDenied("Evidence unavailable.")
    events = visible_audit_events(current, InternalAuditEvent.objects.all()).filter(
        known_event_condition(), pk=event_id)
    # Generic IW13 approval evidence lacks a direct case target. Exclude it
    # rather than allowing a reference to another case through this path.
    return scope_remediation_audit(AnonymousUser(), events).only("pk", "category", "action", "target_type", "target_id", "created_at").first()


@transaction.atomic
def link_evidence(actor, name, case_id, *, event_id):
    domain = domain_for(name)
    _preflight(actor, domain.read, domain.manage, Capability.IW13_EVIDENCE_LINK, Capability.IW13_EVIDENCE_READ)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, domain.manage, Capability.IW13_EVIDENCE_LINK,
                       Capability.IW13_EVIDENCE_READ)
    if name in ("safety", "privacy", "compliance") and row.status in ("reviewed", "resolved", "closed"):
        raise ValueError("Investigation no longer accepts evidence.")
    source = _source(current, event_id)
    if source is None:
        raise PermissionDenied("Evidence unavailable.")
    # Never link another restricted case's own audit trail into this case.
    if source.target_type.startswith("iw13_") and (source.target_type, source.target_id) != (domain.target, row.pk.hex):
        raise PermissionDenied("Evidence unavailable.")
    if name == "safety" and source.target_type.startswith("iw13_"):
        raise PermissionDenied("Evidence unavailable.")
    reference, created = EvidenceReference.objects.get_or_create(
        **{domain.field: row, "source_event": source}, defaults={"linked_by": current})
    if created:
        if name in ("safety", "privacy", "compliance"):
            row.revision += 1
            row.save(update_fields=["revision", "updated_at"])
        _audit(current, name, row, "evidence_link", evidence_reference=str(reference.pk))
    return reference


@transaction.atomic
def read_evidence(actor, name, case_id, reference_id):
    """Reauthorize the case AND source on every read; return no raw evidence."""
    domain = domain_for(name)
    _preflight(actor, domain.read, Capability.IW13_EVIDENCE_READ)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, Capability.IW13_EVIDENCE_READ)
    reference = EvidenceReference.objects.filter(pk=_uuid(reference_id), **{domain.field: row}).first()
    if reference is None or not reference.source_event_id:
        raise PermissionDenied("Evidence unavailable.")
    source = _source(current, reference.source_event_id)
    if source is None or (source.target_type.startswith("iw13_") and
                          (source.target_type, source.target_id) != (domain.target, row.pk.hex)):
        raise PermissionDenied("Evidence unavailable.")
    _audit(current, name, row, "evidence_read", evidence_reference=str(reference.pk))
    # No target identifiers, raw metadata, names, reason, or links in projection.
    return {"reference": reference.pk, "category": source.category, "action": source.action,
            "occurred_at": source.created_at}


@transaction.atomic
def request_remediation(actor, name, case_id, *, kind, expected_revision):
    """One independent, review-only approval per action and assignment revision."""
    from .governance import create_approval
    from .iw13_approvals import approval_values
    domain = domain_for(name)
    _preflight(actor, domain.read, domain.manage, Capability.IW13_REMEDIATION_REQUEST)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, domain.manage, Capability.IW13_REMEDIATION_REQUEST)
    if not isinstance(kind, str) or kind not in domain.remedies:
        raise ValueError("Invalid remediation classification.")
    if type(expected_revision) is not int or row.revision != expected_revision:
        raise ValueError("Case changed; reload before requesting review.")
    if row.status in ("resolved", "closed", "reviewed"):
        raise ValueError("Investigation no longer accepts review proposals.")
    if name == "safety":
        from .iw13_safety import has_available_evidence
        if row.status not in ("investigating", "escalated") or not has_available_evidence(row, current, require_source_access=True):
            raise ValueError("Investigation and available evidence are required before proposing review.")
    if name in ("privacy", "compliance"):
        from .iw13_governance import review_ready
        if not review_ready(name, row, current):
            raise ValueError("Governance review prerequisites are missing.")
    existing = RemediationAction.objects.filter(**{domain.field: row}, kind=kind,
                                               case_revision=row.revision).first()
    if existing is not None:
        if existing.requested_by_id != current.pk or not existing.approval_id:
            raise PermissionDenied("Remediation unavailable.")
        return existing
    executive = Department.objects.filter(code="executive", is_active=True).first()
    if executive is None:
        raise PermissionDenied("Independent review unavailable.")
    action = RemediationAction.objects.create(**{domain.field: row}, kind=kind,
                                               case_revision=row.revision, requested_by=current)
    create_approval(requester_user=current, requester_employee=getattr(current, "employee_profile", None),
                    approver_department=executive, **approval_values(action))
    action.refresh_from_db()
    _audit(current, name, row, "remediation_request", remediation_reference=str(action.pk))
    return action

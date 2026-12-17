"""Minimized support referrals and human-governed safety investigations.

A referral is a report, not a finding. No enforcement or notification side
effects are authorized by a case decision; domain owners retain their gates.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .access import Capability
from .iw13_access import DOMAINS, active_identity, permits, scoped_records
from .iw13_models import EvidenceReference, RemediationAction, SafetyReferral, TrustSafetyCase as Case
from .iw13_services import _audit, _lock_identities, _locked_case, _preflight, _source, _uuid, open_case
from .models import SupportTicket
from .support_permissions import visible_tickets

DOMAIN = DOMAINS["safety"]
REFER_CAPS = (Capability.IW13_SAFETY_REFER, Capability.SUPPORT_MANAGE)
FINAL_TICKETS = (SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED)


def referral_controls(actor, ticket_id):
    """Support-only receipt. No investigation identifier, status or outcome."""
    current = active_identity(actor)
    if not permits(current, *REFER_CAPS):
        return {}
    ticket = visible_tickets(current).filter(pk=ticket_id).only("status", "duplicate_of_id").first()
    if ticket is None:
        return {}
    referred = SafetyReferral.objects.filter(ticket_id=ticket_id).exists()
    return {"safety_referred": referred, "safety_referral_choices": Case.Kind.choices
            if not referred and ticket.status not in FINAL_TICKETS and not ticket.duplicate_of_id else ()}


@transaction.atomic
def refer_ticket(actor, ticket_id, *, kind):
    """Idempotent handoff from an authorized, active, primary support ticket."""
    _preflight(actor, *REFER_CAPS)
    current = _lock_identities(actor)
    if not permits(current, *REFER_CAPS) or type(ticket_id) is not int or not 0 < ticket_id < 2**63:
        raise PermissionDenied("Referral unavailable.")
    ticket = visible_tickets(current).select_for_update().filter(pk=ticket_id).first()
    if ticket is None:
        raise PermissionDenied("Referral unavailable.")
    if not isinstance(kind, str) or kind not in Case.Kind.values:
        raise ValueError("Choose a safety classification.")
    existing = SafetyReferral.objects.filter(ticket=ticket).first()
    if existing:
        if existing.kind != kind:
            raise ValueError("This support request has already been referred.")
        return
    if ticket.status in FINAL_TICKETS or ticket.duplicate_of_id:
        raise ValueError("Only active primary support requests can be referred.")
    SafetyReferral.objects.create(ticket=ticket, kind=kind, created_by=current)
    from .governance import record_audit
    record_audit(actor=getattr(current, "employee_profile", None), category="support",
                 action="internal.ticket.safety_referral", target_type="support_ticket",
                 target_id=ticket.reference, summary="Referred support concern")


def visible_referrals(actor):
    """Restricted queue projection. No ticket identifiers or report text."""
    current = active_identity(actor)
    if not permits(current, DOMAIN.read):
        return SafetyReferral.objects.none().values("id", "kind", "created_at")
    return SafetyReferral.objects.filter(Q(case__isnull=True, ticket__isnull=False) |
        Q(case__in=scoped_records(current, DOMAIN))).order_by("-created_at", "-id").values("id", "kind", "created_at")


@transaction.atomic
def promote_referral(actor, referral_id):
    _preflight(actor, DOMAIN.read, DOMAIN.manage)
    current = _lock_identities(actor)
    if not permits(current, DOMAIN.read, DOMAIN.manage):
        raise PermissionDenied("Referral unavailable.")
    referral = SafetyReferral.objects.select_for_update().filter(pk=_uuid(referral_id)).first()
    if referral is None:
        raise PermissionDenied("Referral unavailable.")
    if referral.case_id:
        return _locked_case(current, DOMAIN, referral.case_id, DOMAIN.manage)
    if not referral.ticket_id or not SupportTicket.objects.select_for_update().filter(pk=referral.ticket_id).exists():
        raise PermissionDenied("Referral unavailable.")
    case = open_case(current, "safety", referral.kind)
    referral.case = case
    referral.save(update_fields=["case"])
    _audit(current, "safety", case, "referral_link", referral_id=str(referral.pk))
    return case


@transaction.atomic
def read_referral(actor, case_id):
    _preflight(actor, DOMAIN.read, Capability.IW13_EVIDENCE_READ)
    current = _lock_identities(actor)
    case = _locked_case(current, DOMAIN, case_id, Capability.IW13_EVIDENCE_READ)
    referral = SafetyReferral.objects.filter(case=case).first()
    if referral is None:
        raise PermissionDenied("Referral unavailable.")
    # Original report content and attachments remain in support, never duplicated.
    # Expose the existing route reference only with independent source access.
    reference = visible_tickets(current).filter(pk=referral.ticket_id).values_list("reference", flat=True).first()
    _audit(current, "safety", case, "referral_read", referral_id=str(referral.pk))
    return {"kind": referral.kind, "received_at": referral.created_at,
            "source_available": referral.ticket_id is not None, "ticket_reference": reference}


def has_available_evidence(case, current, *, require_source_access=False):
    """A report is provenance, not proof; positive review needs source access."""
    refs = SafetyReferral.objects.filter(case=case, ticket__isnull=False)
    if require_source_access:
        refs = refs.filter(ticket_id__in=visible_tickets(current).order_by().values("pk"))
    if refs.exists():
        return True
    ids = EvidenceReference.objects.filter(safety_case=case, source_event__isnull=False).values_list("source_event_id", flat=True)[:100]
    return any(source is not None and not source.target_type.startswith("iw13_")
               for source in (_source(current, identifier) for identifier in ids))


@transaction.atomic
def advance_case(actor, case_id, *, expected_revision, operation, severity=None, disposition=None):
    _preflight(actor, DOMAIN.read, DOMAIN.manage)
    current = _lock_identities(actor)
    row = _locked_case(current, DOMAIN, case_id, DOMAIN.manage)
    if type(expected_revision) is not int or expected_revision != row.revision:
        raise ValueError("Case changed; reload before continuing.")
    status = Case.Status
    now = timezone.now()
    if operation == "acknowledge" and row.status == status.OPEN:
        if severity not in Case.Severity.values or severity == Case.Severity.UNASSESSED:
            raise ValueError("Assess severity before investigation.")
        row.status, row.severity, row.acknowledged_at = status.INVESTIGATING, severity, now
    elif operation == "escalate" and row.status == status.INVESTIGATING:
        if severity not in (Case.Severity.HIGH, Case.Severity.CRITICAL):
            raise ValueError("Escalation requires high or critical assessed severity.")
        row.status, row.severity = status.ESCALATED, severity
    elif operation == "record_review" and row.status in (status.INVESTIGATING, status.ESCALATED):
        from .approval_validation import has_review_evidence
        from .iw13_approvals import _approval_matches
        proposals = RemediationAction.objects.filter(safety_case=row, kind=RemediationAction.Kind.SAFETY_REVIEW,
            case_revision=row.revision, approval__status="approved").select_related("approval")
        approved = next((a for a in proposals if _approval_matches(a, a.approval)
            and a.approval.reviewed_by_user_id and a.approval.requester_user_id != a.approval.reviewed_by_user_id
            and has_review_evidence(a.approval)), None)
        if approved is None or not has_available_evidence(row, current, require_source_access=True):
            raise PermissionDenied("Independent review or available evidence missing.")
        row.reviewed_remediation, row.status = approved, status.REVIEWED
    elif operation == "resolve" and row.status in (status.INVESTIGATING, status.ESCALATED, status.REVIEWED):
        if disposition not in Case.Disposition.values:
            raise ValueError("Choose a supported disposition.")
        if disposition == Case.Disposition.REFERRED:
            from .approval_validation import has_review_evidence
            from .iw13_approvals import _approval_matches
            action = row.reviewed_remediation
            if (row.status != status.REVIEWED or action is None or action.safety_case_id != row.pk
                    or action.case_revision != row.revision - 1 or action.kind != RemediationAction.Kind.SAFETY_REVIEW
                    or not action.approval_id or action.approval.status != "approved"
                    or not _approval_matches(action, action.approval) or not has_review_evidence(action.approval)):
                raise PermissionDenied("Referral requires independent review evidence.")
        if not has_available_evidence(row, current, require_source_access=disposition == Case.Disposition.REFERRED):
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
    _audit(current, "safety", row, "transition", operation=operation, status=row.status, severity=row.severity)
    return row

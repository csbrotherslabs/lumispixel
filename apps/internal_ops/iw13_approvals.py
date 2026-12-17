"""Typed review bridge to existing ApprovalRequest; no execution handler."""
from uuid import UUID

from django.core.exceptions import PermissionDenied

from .access import Capability
from .iw13_access import (REMEDIATION_KIND, REMEDIATION_TARGET, active_identity,
                          case_for_reference, permits, scoped_records)
from .iw13_models import RemediationAction

REASON = "Review-only IW13 proposal. No account, media, or data change is authorized by Batch A."


def approval_values(action):
    name, _, _ = case_for_reference(action)
    return {
        "kind": REMEDIATION_KIND,
        "risk_level": "high",
        "title": action.get_kind_display(),
        "reason": REASON,
        "target_type": REMEDIATION_TARGET,
        "target_id": action.pk.hex,
        "proposed_changes": {"iw13_policy_version": 1, "domain": name, "action": action.kind,
                             "case_revision": action.case_revision},
    }


def _load_action(target_id, *, lock=False):
    try:
        identifier = UUID(hex=target_id)
        if identifier.hex != target_id:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise PermissionError("Remediation unavailable.") from None
    rows = RemediationAction.objects.select_for_update() if lock else RemediationAction.objects.all()
    action = rows.filter(pk=identifier).first()
    if action is None:
        raise PermissionError("Remediation unavailable.")
    return action


def _matches(action, *, kind, risk_level, title, reason, target_type, target_id, proposed_changes):
    expected = approval_values(action)
    # bool is an int subtype; enforce actual JSON integer types.
    if (not isinstance(proposed_changes, dict) or type(proposed_changes.get("iw13_policy_version")) is not int
            or type(proposed_changes.get("case_revision")) is not int):
        return False
    return expected == dict(kind=kind, risk_level=risk_level, title=title, reason=reason,
                            target_type=target_type, target_id=target_id, proposed_changes=proposed_changes)


def _approval_matches(action, approval):
    return action.approval_id == approval.pk and action.requested_by_id == approval.requester_user_id and _matches(
        action, kind=approval.kind, risk_level=approval.risk_level, title=approval.title,
        reason=approval.reason, target_type=approval.target_type, target_id=approval.target_id,
        proposed_changes=approval.proposed_changes)


def validate_request(*, user, kind, risk, title, reason, target_type, target_id, changes, department):
    """Creation and positive review revalidate current case scope and contract."""
    action = _load_action(target_id)
    current = active_identity(user)
    name, domain, case_id = case_for_reference(action)
    if (not permits(current, domain.read, domain.manage, Capability.IW13_REMEDIATION_REQUEST)
            or action.requested_by_id != current.pk or action.kind not in domain.remedies
            or department is None or department.code != "executive" or not department.is_active
            or not _matches(action, kind=kind, risk_level=risk, title=title, reason=reason,
                            target_type=target_type, target_id=target_id, proposed_changes=changes)
            or not scoped_records(current, domain).filter(pk=case_id, revision=action.case_revision).exists()):
        raise PermissionError("Remediation unavailable.")
    if name == "safety":
        from .iw13_safety import has_available_evidence
        case = scoped_records(current, domain).filter(pk=case_id, revision=action.case_revision,
            status__in=("investigating", "escalated")).first()
        if case is None or not has_available_evidence(case, current, require_source_access=True):
            raise PermissionError("Remediation unavailable.")

    if name in ("privacy", "compliance"):
        from .iw13_governance import review_ready
        case = scoped_records(current, domain).filter(pk=case_id, revision=action.case_revision).first()
        if case is None or not review_ready(name, case, current):
            raise PermissionError("Remediation unavailable.")


def bind_approval(approval):
    """Single transactional bind BEFORE existing approval audit/notification."""
    action = _load_action(approval.target_id, lock=True)
    if action.approval_id is not None or action.requested_by_id != approval.requester_user_id:
        raise PermissionError("Remediation unavailable.")
    action.approval_id = approval.pk
    if not _approval_matches(action, approval):
        raise PermissionError("Remediation unavailable.")
    action.save(update_fields=["approval"])


def can_review(user, approval):
    current = active_identity(user)
    if (not permits(current, Capability.IW13_REMEDIATION_REVIEW)
            or approval.requester_user_id == current.pk
            or not approval.requester_user_id or not approval.approver_department_id
            or approval.approver_department.code != "executive" or not approval.approver_department.is_active):
        return False
    try:
        action = _load_action(approval.target_id)
        _, domain, case_id = case_for_reference(action)
        return (_approval_matches(action, approval)
                and domain.model.objects.filter(pk=case_id, revision=action.case_revision).exists())
    except (PermissionError, PermissionDenied, ValueError):
        return False


def lock_review_context(approval, reviewer):
    """Cooperate with case reassignment and identity revocation before decision.

    The existing approval workflow already owns the approval row lock; do not
    acquire it again in any IW13 case command. Lock provisioning then identities
    and case, and revalidate the complete review contract in governance.
    """
    from .iw13_services import _lock_identities
    if not approval.requester_user_id:
        raise PermissionError("Remediation unavailable.")
    try:
        current = _lock_identities(reviewer, approval.requester_user_id)
        action = _load_action(approval.target_id, lock=True)
        _, domain, case_id = case_for_reference(action)
        row = domain.model.objects.select_for_update().filter(pk=case_id, revision=action.case_revision).first()
        if row is None or not can_review(current, approval):
            raise PermissionError("Remediation unavailable.")
    except PermissionDenied as exc:
        raise PermissionError("Remediation unavailable.") from exc


# The ordinary approval form accepts text. IW13 intentionally accepts only
# these fixed reason labels so that sensitive case content is never copied
# into the broadly used approval or notification infrastructure.
DECISION_NOTES = {
    "approved": ("Scope reviewed.",),
    "rejected": ("Insufficient evidence.", "Scope not approved."),
    "cancelled": ("Proposal withdrawn.", "Superseded."),
}


def validate_note(decision, note):
    allowed = DECISION_NOTES.get(decision, ())
    if note.strip() not in allowed:
        raise ValueError("Use an IW13 decision reason: " + " / ".join(allowed))


def lock_cancel_context(approval, actor):
    """A cancellation must serialize with reassignment and identity revocation.

    Unlike approval, an administrator may cancel a stale revision.
    """
    from .iw13_access import visible_remediation_approvals
    from .iw13_services import _lock_identities
    try:
        current = _lock_identities(actor)
        action = _load_action(approval.target_id, lock=True)
        _, domain, case_id = case_for_reference(action)
        row = domain.model.objects.select_for_update().filter(pk=case_id).first()
        if (row is None or not _approval_matches(action, approval)
                or not visible_remediation_approvals(current).filter(pk=approval.pk).exists()):
            raise PermissionError("Remediation unavailable.")
    except PermissionDenied as exc:
        raise PermissionError("Remediation unavailable.") from exc

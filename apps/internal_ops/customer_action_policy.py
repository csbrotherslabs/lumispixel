"""IW6.4 lifecycle preflight only. No mutation, approval creation or execution."""
from dataclasses import dataclass
from uuid import UUID

from django.core.exceptions import PermissionDenied

from apps.accounts.models import User
from .access import Capability, fresh_capability_actor
from .customer_privacy import _customer_scope
from .approval_validation import has_review_evidence
from .governance import can_review_approval
from .models import ApprovalRequest, Department

POLICY_VERSION = 1
_TRANSITIONS = {
    (User.AccountStatus.ACTIVE, User.AccountStatus.RESTRICTED),
    (User.AccountStatus.ACTIVE, User.AccountStatus.SUSPENDED),
    (User.AccountStatus.RESTRICTED, User.AccountStatus.SUSPENDED),
    (User.AccountStatus.RESTRICTED, User.AccountStatus.ACTIVE),
    (User.AccountStatus.SUSPENDED, User.AccountStatus.ACTIVE),
}


@dataclass(frozen=True)
class LifecycleIntent:
    user_id: UUID
    expected_status: str
    desired_status: str
    expected_is_active: bool
    reason: str

    def proposed_changes(self):
        return {"policy_version": POLICY_VERSION, "expected_status": self.expected_status,
                "desired_status": self.desired_status, "expected_is_active": self.expected_is_active}


def _target(user_id):
    target = _customer_scope(user_id).values("pk", "account_status", "is_active",
                                             "is_staff", "is_superuser", "employee_profile__pk").first()
    if target is None or target["is_staff"] or target["is_superuser"] or target["employee_profile__pk"] is not None:
        raise PermissionDenied("Customer action target is unavailable.")
    return target


def _intent(current, user_id, expected_status, desired_status, expected_is_active, reason):
    if not isinstance(user_id, UUID) or current.pk == user_id:
        raise PermissionDenied("Customer action target is unavailable.")
    if not isinstance(expected_status, str) or not isinstance(desired_status, str):
        raise ValueError("Invalid lifecycle state.")
    if (expected_status, desired_status) not in _TRANSITIONS or type(expected_is_active) is not bool:
        raise ValueError("Unsupported lifecycle transition.")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 4000:
        raise ValueError("A bounded reason is required.")
    target = _target(user_id)
    if target["account_status"] != expected_status or target["is_active"] != expected_is_active:
        raise ValueError("Customer state changed; request a new review.")
    return LifecycleIntent(user_id, expected_status, desired_status, expected_is_active, reason.strip())


def lifecycle_request_preflight(actor, user_id, *, expected_status, desired_status, expected_is_active, reason):
    current = fresh_capability_actor(actor, Capability.CUSTOMER_READ, Capability.CUSTOMER_LIFECYCLE_REQUEST)
    intent = _intent(current, user_id, expected_status, desired_status, expected_is_active, reason)
    if not Department.objects.filter(code="executive", is_active=True).exists():
        raise PermissionDenied("Executive review is unavailable.")
    return intent


def lifecycle_review_preflight(actor, approval_id):
    """Check persisted evidence, not a caller-supplied approval object.

    NOT execution authority. IW6.10 must implement a locked atomic executor,
    revalidate within its transaction, enforce account/session/link semantics
    and record execution. Current generic approvals remain review-only.
    """
    current = fresh_capability_actor(actor, Capability.CUSTOMER_READ, Capability.CUSTOMER_LIFECYCLE_EXECUTE)
    if not isinstance(approval_id, UUID):
        raise ValueError("An approval UUID is required.")
    approval = ApprovalRequest.objects.select_related("approver_department", "requester_user",
        "reviewed_by_user").filter(pk=approval_id).first()
    if (approval is None or approval.kind != ApprovalRequest.Kind.ACCOUNT_RESTRICTION
        or approval.status != ApprovalRequest.Status.APPROVED or approval.executed_at is not None
        or approval.risk_level not in (ApprovalRequest.Risk.HIGH, ApprovalRequest.Risk.CRITICAL)
        or approval.target_type != "accounts.User" or not approval.approver_department_id
        or approval.approver_department.code != "executive" or not approval.approver_department.is_active
        or not approval.requester_user_id or not approval.reviewed_by_user_id or not approval.reviewed_at
        or len({current.pk, approval.requester_user_id, approval.reviewed_by_user_id}) != 3):
        raise PermissionDenied("Lifecycle review evidence is unavailable.")
    changes = approval.proposed_changes
    if (not isinstance(changes, dict) or set(changes) != {"policy_version", "expected_status",
        "desired_status", "expected_is_active"} or type(changes["policy_version"]) is not int
        or changes["policy_version"] != POLICY_VERSION):
        raise PermissionDenied("Lifecycle review evidence is unavailable.")
    requester = fresh_capability_actor(approval.requester_user, Capability.CUSTOMER_READ,
                                       Capability.CUSTOMER_LIFECYCLE_REQUEST)
    reviewer = fresh_capability_actor(approval.reviewed_by_user, Capability.CUSTOMER_SECURITY_READ)
    requester_profile = getattr(requester, "employee_profile", None)
    reviewer_profile = getattr(reviewer, "employee_profile", None)
    if ((approval.requester_id is not None and getattr(requester_profile, "pk", None) != approval.requester_id)
        or (approval.reviewed_by_id is not None and getattr(reviewer_profile, "pk", None) != approval.reviewed_by_id)
        or not can_review_approval(reviewer, reviewer_profile, approval) or not has_review_evidence(approval)):
        raise PermissionDenied("Lifecycle review evidence is unavailable.")
    try:
        user_id = UUID(approval.target_id)
    except (ValueError, TypeError, AttributeError):
        raise PermissionDenied("Lifecycle review evidence is unavailable.")
    if str(user_id) != approval.target_id or user_id in (requester.pk, reviewer.pk):
        raise PermissionDenied("Customer action target is unavailable.")
    return _intent(current, user_id, changes["expected_status"], changes["desired_status"],
                   changes["expected_is_active"], approval.reason)

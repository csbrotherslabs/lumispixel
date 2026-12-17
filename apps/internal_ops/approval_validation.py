"""Server-owned approval request contracts and review evidence."""
import hashlib
import json

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Plan, Subscription
from apps.billing.commercial_terms import validate_request_terms
from .access import Capability, can_enter_internal, has_capability
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent

RESOURCE_KINDS = frozenset({ApprovalRequest.Kind.AI_CREDITS, ApprovalRequest.Kind.PLAN_OVERRIDE})
REVIEW_ONLY_KINDS = frozenset({ApprovalRequest.Kind.ACCOUNT_RESTRICTION,
    ApprovalRequest.Kind.EMPLOYEE_ACCESS, ApprovalRequest.Kind.DATA_EXPORT, ApprovalRequest.Kind.OTHER})
RISK_ORDER = {value: index for index, value in enumerate(ApprovalRequest.Risk.values)}


def fresh_actor(user, employee):
    if not getattr(user, "is_authenticated", False) or not user.pk:
        raise PermissionError("Internal employee access is required.")
    fresh = get_user_model().objects.filter(pk=user.pk).first()
    if fresh is None:
        raise PermissionError("Internal employee access is required.")
    profile = EmployeeProfile.objects.select_related("user", "department", "role").filter(user_id=fresh.pk).first()
    if employee is not None and (profile is None or profile.pk != employee.pk):
        raise PermissionError("Employee actor does not match the account.")
    if not can_enter_internal(fresh, profile):
        raise PermissionError("Internal employee access is required.")
    return fresh, profile


def validate_request(*, user, employee, kind, risk, title, reason, target_type, target_id,
                     changes, department):
    if kind not in RESOURCE_KINDS | REVIEW_ONLY_KINDS | {ApprovalRequest.Kind.IW13_REMEDIATION} or risk not in RISK_ORDER:
        raise ValueError("Invalid approval type or risk level.")
    for value, maximum, required in ((title, 180, True), (reason, 4000, True),
                                     (target_type, 80, False), (target_id, 100, False)):
        if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
            raise ValueError("Invalid approval title, reason or target.")
    if not isinstance(changes, dict):
        raise ValueError("Proposed changes must be a JSON object.")
    try:
        if len(json.dumps(changes, allow_nan=False).encode("utf-8")) > 8192:
            raise ValueError("Proposed changes exceed the supported size.")
    except (TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Invalid proposed changes.") from exc
    if department is not None and not Department.objects.filter(pk=department.pk, is_active=True).exists():
        raise ValueError("The approver department is no longer active.")
    if kind == ApprovalRequest.Kind.IW13_REMEDIATION:
        from .iw13_approvals import validate_request as validate_remediation
        return validate_remediation(user=user, kind=kind, risk=risk, title=title, reason=reason,
                                    target_type=target_type, target_id=target_id, changes=changes,
                                    department=department)
    if target_type.startswith("iw13_") or "iw13_policy_version" in changes:
        raise ValueError("Use the dedicated Trust & Safety review operation.")
    if kind in RESOURCE_KINDS:
        capability = Capability.AI_READ if kind == ApprovalRequest.Kind.AI_CREDITS else Capability.BILLING_READ
        if not has_capability(user, capability, employee):
            raise PermissionError("Resource request access is required.")
        if department is None or department.code != "finance":
            raise ValueError("Resource requests must be routed to active Finance.")
        if target_type != "photographer_profile":
            raise ValueError("Resource requests require a photographer workspace target.")
        try:
            exists = PhotographerProfile.objects.filter(pk=target_id).exists()
        except (ValueError, TypeError, ValidationError, OverflowError):
            exists = False
        if not exists:
            raise ValueError("The photographer workspace does not exist.")
        if kind == ApprovalRequest.Kind.AI_CREDITS:
            units = changes.get("purchased_units")
            maximum = connection.ops.integer_field_range("PositiveBigIntegerField")[1]
            if set(changes) != {"purchased_units"} or type(units) is not int or not 0 < units <= maximum:
                raise ValueError("AI grants require a positive integer purchased_units payload.")
            minimum = ApprovalRequest.Risk.HIGH if units >= 10000 else ApprovalRequest.Risk.MEDIUM
        else:
            legacy_keys = {"plan_code", "previous_plan_code"}
            if set(changes) not in (legacy_keys, legacy_keys | {"commercial_terms"}) or any(
                not isinstance(changes[k], str) or not changes[k] or len(changes[k]) > 40 for k in legacy_keys):
                raise ValueError("Plan overrides require valid current and requested plan codes.")
            if not Plan.objects.filter(code=changes["plan_code"], is_active=True).exists():
                raise ValueError("The requested plan is unavailable.")
            if "commercial_terms" in changes:
                subscription = Subscription.objects.select_related("plan").filter(photographer_id=target_id).first()
                if subscription is None:
                    raise ValueError("Subscription is not provisioned.")
                validate_request_terms(subscription, changes)
            minimum = ApprovalRequest.Risk.HIGH
        if RISK_ORDER[risk] < RISK_ORDER[minimum]:
            raise ValueError("The requested risk level is below the required minimum.")
    elif kind != ApprovalRequest.Kind.OTHER:
        if department is not None and department.code != "executive":
            raise ValueError("Sensitive review-only requests require Executive review.")
        if RISK_ORDER[risk] < RISK_ORDER[ApprovalRequest.Risk.HIGH]:
            raise ValueError("Sensitive review-only requests require high or critical risk.")


def request_digest(approval):
    payload = {"reference": approval.reference, "kind": approval.kind, "risk": approval.risk_level,
               "title": approval.title, "reason": approval.reason, "target_type": approval.target_type,
               "target_id": approval.target_id, "changes": approval.proposed_changes,
               "requester": str(approval.requester_user_id), "employee": str(approval.requester_id),
               "department": str(approval.approver_department_id)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def has_review_evidence(approval):
    if not approval.reviewed_by_user_id or not approval.reviewed_at:
        return False
    try:
        digest = request_digest(approval)
    except (ValueError, TypeError, RecursionError):
        return False
    return InternalAuditEvent.objects.filter(category=InternalAuditEvent.Category.SECURITY,
        action="approval.request.approved", target_type="approval_request", target_id=approval.reference,
        metadata__reviewer_user_id=str(approval.reviewed_by_user_id),
        metadata__request_digest=digest,
        metadata__reviewed_at=approval.reviewed_at.isoformat()).exists()

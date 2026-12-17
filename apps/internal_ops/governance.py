import json

from django.db import transaction
from django.utils import timezone

from apps.notifications.models import Notification
from apps.notifications.services import notify_user

from .access import can_enter_internal
from .approval_permissions import visible_approvals
from .models import ApprovalRequest, EmployeeProfile, InternalAuditEvent
from .approval_validation import RESOURCE_KINDS, fresh_actor, request_digest, validate_request


def actor_for_request(request):
    return getattr(request, "employee_profile", None)


def record_audit(*, actor=None, category, action, target_type="", target_id="", summary, reason="", metadata=None):
    return InternalAuditEvent.objects.create(
        actor=actor,
        category=category,
        action=action,
        target_type=target_type,
        target_id=str(target_id or ""),
        summary=summary,
        reason=reason,
        metadata=metadata or {},
    )


def _active_department_users(department):
    if not department:
        return []
    return [
        profile.user
        for profile in EmployeeProfile.objects.filter(
            status=EmployeeProfile.Status.ACTIVE,
            department=department,
            user__is_active=True,
        ).select_related("user")
    ]


def _executive_users():
    return [
        profile.user
        for profile in EmployeeProfile.objects.filter(
            status=EmployeeProfile.Status.ACTIVE,
            department__code="executive",
            user__is_active=True,
        ).select_related("user")
    ]


def _notify(users, *, title, message, approval):
    seen = set()
    for user in users:
        if not user or user.pk in seen:
            continue
        seen.add(user.pk)
        if not visible_approvals(user).filter(pk=approval.pk).exists():
            continue
        notify_user(
            recipient=user,
            category=Notification.Category.SYSTEM,
            title=title,
            message=message,
            action_url=f"/internal/approvals/{approval.reference}/",
            action_label="Open approval",
            metadata={"approval_reference": approval.reference, "risk_level": approval.risk_level},
        )


def can_review_approval(user, employee, approval):
    if (approval.kind == ApprovalRequest.Kind.EMPLOYEE_ACCESS and approval.target_type == "employee_profile"
            and isinstance(approval.proposed_changes, dict)
            and approval.proposed_changes.get("employee_policy_version") == 1
            and (approval.proposed_changes.get("target_user") == str(user.pk)
                 or (employee and approval.target_id == employee.employee_id))):
        return False
    if approval.requester_user_id and approval.requester_user_id == user.pk:
        return False
    if approval.requester_id and employee and approval.requester_id == employee.pk:
        return False
    if not can_enter_internal(user, employee):
        return False
    if approval.kind == ApprovalRequest.Kind.IW13_REMEDIATION:
        from .iw13_approvals import can_review
        return can_review(user, approval)
    if approval.target_type.startswith("iw13_"):
        return False
    if user.is_superuser:
        return True
    if employee.role and employee.role.is_executive:
        return True
    if employee.department and employee.department.code == "executive":
        return True
    if approval.kind in RESOURCE_KINDS:
        return bool(approval.approver_department_id and approval.approver_department.is_active
                    and approval.approver_department.code == "finance" and employee.department.code == "finance")
    if approval.kind != ApprovalRequest.Kind.OTHER:
        return False
    return bool(approval.approver_department_id and approval.approver_department.is_active
                and employee.department_id == approval.approver_department_id)


@transaction.atomic
def create_approval(*, requester_user, requester_employee, kind, risk_level, title, reason, target_type="", target_id="", proposed_changes=None, approver_department=None):
    requester_user, requester_employee = fresh_actor(requester_user, requester_employee)
    if approver_department is not None:
        from .models import Department
        approver_department = Department.objects.select_for_update().filter(pk=approver_department.pk, is_active=True).first()
        if approver_department is None:
            raise ValueError("The approver department is no longer active.")
    changes = {} if proposed_changes is None else proposed_changes
    validate_request(user=requester_user, employee=requester_employee, kind=kind, risk=risk_level,
        title=title, reason=reason, target_type=target_type, target_id=target_id,
        changes=changes, department=approver_department)
    approval = ApprovalRequest.objects.create(
        requester=requester_employee,
        requester_user=requester_user,
        kind=kind,
        risk_level=risk_level,
        title=title,
        reason=reason,
        target_type=target_type,
        target_id=target_id,
        proposed_changes=changes,
        approver_department=approver_department,
    )
    if kind == ApprovalRequest.Kind.IW13_REMEDIATION:
        from .iw13_approvals import bind_approval
        bind_approval(approval)
    record_audit(
        actor=requester_employee,
        category=InternalAuditEvent.Category.SECURITY,
        action="approval.request.create",
        target_type="approval_request",
        target_id=approval.reference,
        summary=f"Created approval request {approval.reference}",
        reason=reason,
        metadata={
            "kind": kind,
            "risk_level": risk_level,
            "target_type": target_type,
            "target_id": target_id,
            "proposed_changes": approval.proposed_changes,
            "requester_user_id": str(requester_user.pk),
        },
    )
    reviewers = _active_department_users(approver_department)
    if risk_level in {ApprovalRequest.Risk.HIGH, ApprovalRequest.Risk.CRITICAL} or not reviewers:
        reviewers += _executive_users()
    reviewers = [user for user in reviewers if can_review_approval(user, getattr(user, "employee_profile", None), approval)]
    _notify(
        reviewers,
        title=f"Approval needed: {approval.reference}",
        message="An internal approval is awaiting review.",
        approval=approval,
    )
    return approval


@transaction.atomic
def decide_approval(*, approval, reviewer_user, reviewer_employee, decision, note):
    approval = ApprovalRequest.objects.select_for_update().get(pk=approval.pk)
    if approval.status != ApprovalRequest.Status.PENDING:
        raise ValueError("Only pending approvals can be reviewed.")
    if decision not in {ApprovalRequest.Status.APPROVED, ApprovalRequest.Status.REJECTED}:
        raise ValueError("Invalid approval decision.")
    if not note.strip():
        raise ValueError("A decision note is required.")
    if approval.kind == ApprovalRequest.Kind.IW13_REMEDIATION:
        from .iw13_approvals import lock_review_context, validate_note
        validate_note(decision, note)
        lock_review_context(approval, reviewer_user)
    reviewer_user, reviewer_employee = fresh_actor(reviewer_user, reviewer_employee)
    if not can_review_approval(reviewer_user, reviewer_employee, approval):
        raise PermissionError("You are not allowed to review this approval.")

    if decision == ApprovalRequest.Status.APPROVED:
        if approval.requester_user is None:
            raise ValueError("Missing requester identity; submit a replacement request.")
        requester, profile = fresh_actor(approval.requester_user, approval.requester)
        validate_request(user=requester, employee=profile, kind=approval.kind, risk=approval.risk_level,
            title=approval.title, reason=approval.reason, target_type=approval.target_type,
            target_id=approval.target_id, changes=approval.proposed_changes, department=approval.approver_department)
    approval.status = decision
    approval.reviewed_by = reviewer_employee
    approval.reviewed_by_user = reviewer_user
    approval.reviewed_at = timezone.now()
    approval.decision_note = note.strip()
    approval.save(update_fields=["status", "reviewed_by", "reviewed_by_user", "reviewed_at", "decision_note", "updated_at"])

    record_audit(
        actor=reviewer_employee,
        category=InternalAuditEvent.Category.SECURITY,
        action=f"approval.request.{decision}",
        target_type="approval_request",
        target_id=approval.reference,
        summary=f"{approval.get_status_display()} approval request {approval.reference}",
        reason=approval.decision_note,
        metadata={
            "reviewer_user_id": str(reviewer_user.pk),
            "request_digest": request_digest(approval) if decision == ApprovalRequest.Status.APPROVED else "",
            "reviewed_at": approval.reviewed_at.isoformat(),
            "requester_user_id": str(approval.requester_user_id or ""),
            "risk_level": approval.risk_level,
            "kind": approval.kind,
        },
    )
    if approval.requester_user:
        _notify(
            [approval.requester_user],
            title=f"Approval {approval.get_status_display().lower()}: {approval.reference}",
            message="An internal approval has been reviewed.",
            approval=approval,
        )
    return approval


@transaction.atomic
def cancel_approval(*, approval, requester_user, requester_employee, reason):
    approval = ApprovalRequest.objects.select_for_update().get(pk=approval.pk)
    if approval.status != ApprovalRequest.Status.PENDING:
        raise ValueError("Only pending approvals can be cancelled.")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("A cancellation reason is required.")
    if approval.kind == ApprovalRequest.Kind.IW13_REMEDIATION:
        from .iw13_approvals import lock_cancel_context, validate_note
        validate_note("cancelled", reason)
        lock_cancel_context(approval, requester_user)
    requester_user, requester_employee = fresh_actor(requester_user, requester_employee)
    own = approval.requester_user_id == requester_user.pk or (
        approval.requester_user_id is None and requester_employee is not None
        and approval.requester_id == requester_employee.pk)
    if not own and not requester_user.is_superuser:
        raise PermissionError("Only the requester or a superuser can cancel this approval.")
    approval.status = ApprovalRequest.Status.CANCELLED
    approval.decision_note = reason.strip()
    approval.reviewed_at = timezone.now()
    approval.save(update_fields=["status", "decision_note", "reviewed_at", "updated_at"])
    record_audit(
        actor=requester_employee,
        category=InternalAuditEvent.Category.SECURITY,
        action="approval.request.cancelled",
        target_type="approval_request",
        target_id=approval.reference,
        summary=f"Cancelled approval request {approval.reference}",
        reason=reason,
        metadata={"requester_user_id": str(requester_user.pk)},
    )
    return approval


def mark_approval_executed(*, approval, executor_user, executor_employee, execution_note, execution_metadata=None):
    """Fail closed for legacy callers; execution belongs to domain services."""
    raise PermissionError("An approval can only be executed by its authorized domain operation.")


def parse_proposed_changes(raw):
    raw = (raw or "").strip()
    if not raw:
        return {}
    if len(raw.encode("utf-8")) > 8192:
        raise ValueError("Proposed changes exceed the supported size.")
    def reject_constant(value):
        raise ValueError("Nonfinite numbers are not valid JSON.")
    try:
        value = json.loads(raw, parse_constant=reject_constant)
    except RecursionError as exc:
        raise ValueError("Proposed changes are too deeply nested.") from exc
    if not isinstance(value, dict):
        raise ValueError("Proposed changes must be a JSON object.")
    return value

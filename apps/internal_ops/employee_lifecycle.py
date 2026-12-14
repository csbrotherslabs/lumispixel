"""Typed employee access approval executor. No generic approval can mutate personnel."""
from hashlib import sha256
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.notifications.models import EmailDelivery, EmailSupersession
from .access import Capability, eligible_employee, has_capability
from .approval_validation import has_review_evidence, request_digest
from .employee_services import (EmployeeManagementError, _assignment, _fresh_manager,
    _lock_provisioning, _privileged_assignment, can_manage_employee_target)
from .governance import create_approval, record_audit, can_review_approval
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole, SupportTicket
from .resource_operations import _complete_execution

User = get_user_model()
KIND = ApprovalRequest.Kind.EMPLOYEE_ACCESS
REQUEST = "employee.access.requested"
EXECUTE = "employee.access.executed"
VERSION = 1
TRANSITIONS = {
    "invited": {"active", "terminated"},
    "active": {"leave", "suspended", "terminated"},
    "leave": {"active", "suspended", "terminated"},
    "suspended": {"active", "terminated"},
    "terminated": {"active"},
}


def _reason(note):
    if not isinstance(note, str) or not note.strip() or len(note) > 500:
        raise EmployeeManagementError("A reason of up to 500 characters is required.")
    return note.strip()


def _state(target):
    # No access timestamp or display-name dependency: routine dashboard visits
    # must not invalidate a request. Bind security-relevant state and revision.
    return {"status": target.status, "department": target.department_id, "role": target.role_id,
            "revision": target.access_revision, "generation": target.user.session_generation,
            "account_status": target.user.account_status, "account_active": target.user.is_active,
            "staff": target.user.is_staff, "superuser": target.user.is_superuser,
            "department_code": target.department.code if target.department_id else None,
            "department_active": target.department.is_active if target.department_id else None,
            "role_active": target.role.is_active if target.role_id else None,
            "role_executive": target.role.is_executive if target.role_id else None,
            "role_department": target.role.department_id if target.role_id else None}


def _destination(dept, role):
    return {"department": dept.pk if dept else None, "role": role.pk if role else None,
            "department_code": dept.code if dept else None, "department_active": dept.is_active if dept else None,
            "role_active": role.is_active if role else None, "role_executive": role.is_executive if role else None,
            "role_department": role.department_id if role else None}


def _locked_target(employee_id):
    profile = EmployeeProfile.objects.filter(employee_id=employee_id).values("pk", "user_id").first()
    if profile is None:
        raise EmployeeManagementError("Employee record is unavailable.")
    User.objects.select_for_update().get(pk=profile["user_id"])
    EmployeeProfile.objects.select_for_update().get(pk=profile["pk"])
    return EmployeeProfile.objects.select_related("user", "department", "role", "role__department").get(pk=profile["pk"])


def _manager(user, actor=None):
    if not getattr(user, "is_authenticated", False):
        raise PermissionError("Employee management access is required.")
    return _fresh_manager(user, actor)


def _target_allowed(user, actor, target):
    if target.user.is_staff or target.user.is_superuser or not can_manage_employee_target(user, target, actor):
        raise PermissionError("This employee access change is not authorized.")


def _dependencies(target, status, dept):
    if status == "active" and dept and dept.pk == target.department_id:
        return
    if Department.objects.filter(leader_id=target.pk).exists():
        raise EmployeeManagementError("Clear or reassign department leadership first.")
    if status != "active" and target.direct_reports.exclude(status="terminated").exists():
        raise EmployeeManagementError("Reassign non-terminated direct reports first.")
    if SupportTicket.objects.filter(assignee=target).exclude(status__in=("resolved", "closed")).exists():
        raise EmployeeManagementError("Reassign or resolve outstanding support tickets first.")


def _validate(user, actor, target, status, dept, role):
    _target_allowed(user, actor, target)
    if status != target.status and status not in TRANSITIONS.get(target.status, set()):
        raise EmployeeManagementError("Unsupported employment transition.")
    if status == target.status and (getattr(dept, "pk", None), getattr(role, "pk", None)) == (target.department_id, target.role_id):
        raise EmployeeManagementError("Choose a different status or assignment.")
    # Preserve assignment on offboarding; change assignment only while active.
    if status != "active" and (getattr(dept, "pk", None), getattr(role, "pk", None)) != (target.department_id, target.role_id):
        raise EmployeeManagementError("Inactive status changes must retain the existing assignment.")
    if status == "active":
        dept, role = _assignment(dept, role, active=True, actor_user=user, actor_employee=actor)
        if not target.user.can_login or not target.user.email_verified:
            raise EmployeeManagementError("An eligible verified account is required for active employment.")
        if target.manager_id and not eligible_employee(target.manager):
            raise EmployeeManagementError("Choose an eligible manager before activation.")
    _dependencies(target, status, dept)
    return dept, role


def _payload(target, status, dept, role):
    return {"employee_policy_version": VERSION, "target_user": str(target.user_id),
            "target_profile": target.pk, "before": _state(target),
            "desired_status": status, "destination": _destination(dept, role)}


def _typed(approval):
    data = approval.proposed_changes
    return (approval.kind == KIND and approval.target_type == "employee_profile"
            and isinstance(data, dict) and type(data.get("employee_policy_version")) is int
            and data["employee_policy_version"] == VERSION)


def dedicated_requests():
    refs = InternalAuditEvent.objects.filter(category="security", action=REQUEST,
        target_type="approval_request").order_by().values("target_id")
    return ApprovalRequest.objects.filter(kind=KIND, target_type="employee_profile", reference__in=refs)


def _creation_matches(approval):
    return _typed(approval) and InternalAuditEvent.objects.filter(
        category="security", action=REQUEST, target_type="approval_request", target_id=approval.reference,
        metadata__request_digest=request_digest(approval)).exists()


@transaction.atomic
def request_employee_access(user, employee_id, *, expected_revision, status, department_id, role_id, reason):
    reason = _reason(reason)
    _lock_provisioning()
    user, actor = _manager(user)
    target = _locked_target(employee_id)
    if type(expected_revision) is not int or expected_revision != target.access_revision:
        raise EmployeeManagementError("The employee access record changed; reload the page.")
    dept = Department.objects.filter(pk=department_id).first() if department_id is not None else None
    role = InternalRole.objects.filter(pk=role_id).first() if role_id is not None else None
    if (department_id is not None and dept is None) or (role_id is not None and role is None):
        raise EmployeeManagementError("Unknown department or role.")
    dept, role = _validate(user, actor, target, status, dept, role)
    if dedicated_requests().filter(target_id=target.employee_id, status__in=("pending", "approved")).exists():
        raise EmployeeManagementError("An employee access request already awaits review or execution.")
    executive = Department.objects.filter(code="executive", is_active=True).first()
    if executive is None:
        raise EmployeeManagementError("Executive review is unavailable.")
    approval = create_approval(requester_user=user, requester_employee=actor, kind=KIND,
        risk_level=ApprovalRequest.Risk.HIGH, title="Employee access change", reason=reason,
        target_type="employee_profile", target_id=target.employee_id,
        proposed_changes=_payload(target, status, dept, role), approver_department=executive)
    record_audit(actor=actor, category="security", action=REQUEST, target_type="approval_request",
                 target_id=approval.reference, summary="Requested governed employee access change",
                 metadata={"request_digest": request_digest(approval)})
    return approval


def can_execute_employee_request(user, approval):
    return (approval.status == "approved" and _typed(approval)
            and has_capability(user, Capability.EMPLOYEE_ASSIGN_EXECUTIVE)
            and user.pk not in (approval.requester_user_id, approval.reviewed_by_user_id)
            and str(user.pk) != approval.proposed_changes.get("target_user")
            and _creation_matches(approval))


def can_withdraw_employee_request(user, approval):
    return (approval.status in ("pending", "approved") and _typed(approval)
            and has_capability(user, Capability.EMPLOYEE_MANAGE)
            and str(user.pk) != approval.proposed_changes.get("target_user")
            and (user.pk == approval.requester_user_id or has_capability(user, Capability.EMPLOYEE_ASSIGN_EXECUTIVE))
            and dedicated_requests().filter(pk=approval.pk).exists())


def _revoke_invitation(target):
    # Remove current pointer (including sent links) and cancel unsent deliveries.
    # Already-submitted provider mail is not recalled.
    scope = sha256(f"employee.invite:{target.pk}".encode()).hexdigest()
    EmailSupersession.objects.filter(scope=scope).update(current=None)
    EmailDelivery.objects.filter(supersession_scope=scope, lifecycle_kind="employee.invite",
        status__in=("pending", "retry")).update(status="cancelled", next_attempt_at=None,
                                                last_error="Employee access changed")


@transaction.atomic
def execute_employee_access(user, approval_id, *, note):
    note = _reason(note)
    approval = ApprovalRequest.objects.select_for_update().filter(pk=approval_id).first()
    if approval is None or not _typed(approval) or approval.status != "approved":
        raise PermissionError("Approved employee access request unavailable.")
    _lock_provisioning()
    user, actor = _manager(user)
    if not can_execute_employee_request(user, approval) or not has_review_evidence(approval):
        raise PermissionError("Independent execution and valid review evidence are required.")
    if (not approval.requester_user_id or not approval.reviewed_by_user_id
            or approval.requester_user_id == approval.reviewed_by_user_id
            or not approval.approver_department_id or approval.approver_department.code != "executive"
            or not approval.approver_department.is_active or approval.risk_level not in ("high", "critical")):
        raise PermissionError("Independent Executive review is required.")
    target = _locked_target(approval.target_id)
    data = approval.proposed_changes
    if str(target.user_id) in {str(user.pk), str(approval.requester_user_id), str(approval.reviewed_by_user_id)}:
        raise PermissionError("The target cannot participate in its own access change.")
    # Re-read requester and reviewer under the shared provisioning lock.
    requester, requester_profile = _manager(approval.requester_user, approval.requester)
    reviewer, reviewer_profile = _manager(approval.reviewed_by_user, approval.reviewed_by)
    if not can_review_approval(reviewer, reviewer_profile, approval):
        raise PermissionError("Reviewer authority is no longer valid.")
    _target_allowed(user, actor, target)
    if data.get("target_profile") != target.pk or data.get("target_user") != str(target.user_id) or data.get("before") != _state(target):
        raise EmployeeManagementError("Employee access state changed; withdraw and submit a replacement request.")
    destination = data.get("destination")
    if not isinstance(destination, dict):
        raise EmployeeManagementError("Invalid reviewed destination.")
    dept = Department.objects.filter(pk=destination.get("department")).first()
    role = InternalRole.objects.filter(pk=destination.get("role")).first()
    if destination != _destination(dept, role):
        raise EmployeeManagementError("Destination assignment changed; submit a replacement request.")
    status = data.get("desired_status")
    dept, role = _validate(requester, requester_profile, target, status, dept, role)
    _validate(user, actor, target, status, dept, role)
    if target.access_revision >= 2**63-1 or target.user.session_generation >= 2**63-1:
        raise EmployeeManagementError("Access revision limit reached.")
    # Never change shared user account status, credentials or customer roles.
    # Existing authentication generation deliberately revokes shared sessions.
    target.user.session_generation += 1
    target.user.save(update_fields=["session_generation", "updated_at"])
    target.status, target.department, target.role = status, dept, role
    target.access_revision += 1
    target.save(update_fields=["status", "department", "role", "access_revision", "updated_at"])
    _revoke_invitation(target)
    record_audit(actor=actor, category="employee", action=EXECUTE, target_type="employee_profile",
        target_id=target.employee_id, summary="Executed governed employee access change", reason=note,
        metadata={"approval_reference": approval.reference, "before": data["before"], "after": _state(target),
                  "executor_user_id": str(user.pk)})
    _complete_execution(approval, user, actor, note, {"access_revision": target.access_revision})
    return target


@transaction.atomic
def withdraw_employee_access(user, approval_id, *, note):
    note = _reason(note)
    approval = ApprovalRequest.objects.select_for_update().filter(pk=approval_id).first()
    _lock_provisioning()
    user, actor = _manager(user)
    if approval is None or not can_withdraw_employee_request(user, approval):
        raise PermissionError("Employee access request withdrawal is not authorized.")
    approval.status = ApprovalRequest.Status.CANCELLED
    approval.decision_note = note
    approval.save(update_fields=["status", "decision_note", "updated_at"])
    record_audit(actor=actor, category="security", action="approval.request.cancelled",
        target_type="approval_request", target_id=approval.reference, summary="Withdrew employee access request",
        reason=note, metadata={"actor_user_id": str(user.pk)})


@transaction.atomic
def acknowledge_onboarding(user):
    _lock_provisioning()
    if not getattr(user, "is_authenticated", False):
        raise PermissionError("Employee authentication required.")
    current = User.objects.select_for_update().get(pk=user.pk)
    employee = EmployeeProfile.objects.select_for_update().filter(user_id=current.pk).first()
    if employee is None:
        raise PermissionError("Employee record required.")
    employee = EmployeeProfile.objects.select_related("user", "department", "role").get(pk=employee.pk)
    if not eligible_employee(employee) or not current.has_usable_password() or not current.email_verified:
        raise PermissionError("Eligible verified employee sign-in is required.")
    if employee.onboarding_acknowledged_at is None:
        employee.onboarding_acknowledged_at = timezone.now()
        employee.save(update_fields=["onboarding_acknowledged_at"])
        record_audit(actor=employee, category="employee", action="employee.onboarding.acknowledged",
            target_type="employee_profile", target_id=employee.employee_id, summary="Acknowledged employee onboarding")
    return employee

"""IW7 organizational writes. Existing provisioning lock serializes cooperating writers."""
from django.core.exceptions import ValidationError
from django.core.validators import validate_slug
from django.db import transaction
from django.db.models import Q

from .access import eligible_employee
from .employee_services import (EmployeeManagementError, _fresh_manager, _lock_provisioning,
                                _manager_assignment, can_assign_executive_role, can_manage_employee_target)
from .governance import record_audit
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole, SupportTicket

SYSTEM_DEPARTMENTS = frozenset({
    "human-resources", "customer-support", "engineering", "ai-operations", "finance",
    "sales", "marketing", "photography-operations", "trust-safety", "executive",
})
PROTECTED_DEPARTMENTS = frozenset({"executive", "human-resources", "trust-safety"})


def _text(value, maximum, label, *, required=True):
    if not isinstance(value, str):
        raise EmployeeManagementError(f"Invalid {label}.")
    value = value.strip()
    if len(value) > maximum or (required and not value):
        raise EmployeeManagementError(f"Invalid {label}.")
    return value


def _code(value, maximum):
    value = _text(value, maximum, "code").lower()
    try:
        validate_slug(value)
    except ValidationError as exc:
        raise EmployeeManagementError("Use a valid identifier.") from exc
    if value in {"all", "unassigned"}:
        raise EmployeeManagementError("This identifier is reserved.")
    return value


def _authorize_protected(user, actor, department):
    if department and department.code in PROTECTED_DEPARTMENTS and not can_assign_executive_role(user, actor):
        raise PermissionError("Executive authorization is required for protected organization records.")


def can_edit_department(user, actor, department):
    from .employee_services import is_employee_manager
    return is_employee_manager(user, actor) and (
        department.code not in PROTECTED_DEPARTMENTS or can_assign_executive_role(user, actor))


def can_edit_role(user, actor, role):
    from .employee_services import is_employee_manager
    return is_employee_manager(user, actor) and not role.is_executive and (
        not role.department_id or role.department.code not in PROTECTED_DEPARTMENTS
        or can_assign_executive_role(user, actor))


def _audit(actor, user, action, obj, before, after, reason, target_type):
    record_audit(actor=actor, category="employee", action=action, target_type=target_type,
                 target_id=obj.pk if target_type != "employee_profile" else obj.employee_id,
                 summary="Organization record changed", reason=reason,
                 metadata={"actor_user_id": str(user.pk), "before": before, "after": after})


def _department_snapshot(obj):
    return {"code": obj.code, "name": obj.name, "description": obj.description,
            "is_active": obj.is_active, "leader_id": obj.leader_id}


def _role_snapshot(obj):
    return {"code": obj.code, "name": obj.name, "description": obj.description,
            "is_active": obj.is_active, "department_id": obj.department_id,
            "is_executive": obj.is_executive}


def _check_version(obj, version):
    if version != obj.updated_at.isoformat():
        raise EmployeeManagementError("This record changed. Reload the page before submitting again.")


@transaction.atomic
def save_department(*, actor_user, actor_employee, name, description, is_active, reason,
                    code=None, department_id=None, leader_id=None, version=None):
    _lock_provisioning()
    user, actor = _fresh_manager(actor_user, actor_employee)
    reason = _text(reason, 500, "reason")
    name = _text(name, 120, "name")
    description = _text(description, 4000, "description", required=False)
    if type(is_active) is not bool:
        raise EmployeeManagementError("Invalid department status.")
    if department_id is None:
        code = _code(code, 60)
        if code in SYSTEM_DEPARTMENTS or Department.objects.filter(code__iexact=code).exists():
            raise EmployeeManagementError("Department identifier is reserved or already exists.")
        obj = Department(code=code)
        before = None
        if leader_id is not None:
            raise EmployeeManagementError("Create the department and assign employees before appointing a leader.")
    else:
        obj = Department.objects.select_for_update().get(pk=department_id)
        _authorize_protected(user, actor, obj)
        _check_version(obj, version)
        if code is not None and code != obj.code:
            raise EmployeeManagementError("Department identifiers are immutable.")
        before = _department_snapshot(obj)
        if obj.code in SYSTEM_DEPARTMENTS and is_active != obj.is_active:
            raise EmployeeManagementError("System department status is protected.")
        if is_active != obj.is_active:
            # Block implicit access grants and revocations through parent state changes.
            if obj.employees.exclude(status=EmployeeProfile.Status.TERMINATED).exists():
                raise EmployeeManagementError("Resolve non-terminated employee assignments before changing department status.")
            if not is_active:
                if obj.roles.filter(is_active=True).exists() or leader_id is not None:
                    raise EmployeeManagementError("Deactivate roles and clear leadership before retiring this department.")
                if obj.support_tickets.exclude(status__in=(SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED)).exists():
                    raise EmployeeManagementError("Resolve or reroute open support tickets before retiring this department.")
                if obj.approval_requests.filter(status__in=(ApprovalRequest.Status.PENDING, ApprovalRequest.Status.APPROVED)).exists():
                    raise EmployeeManagementError("Resolve outstanding approvals before retiring this department.")
    if Department.objects.filter(name__iexact=name).exclude(pk=obj.pk).exists():
        raise EmployeeManagementError("Department name already exists.")
    if leader_id is not None:
        leader = EmployeeProfile.objects.select_related("user", "role", "department").filter(pk=leader_id).first()
        if not is_active or not eligible_employee(leader) or leader.department_id != obj.pk:
            raise EmployeeManagementError("Choose an eligible employee assigned to this active department.")
        if leader_id != obj.leader_id and not can_manage_employee_target(user, leader, actor):
            raise PermissionError("You cannot appoint this employee as department leader.")
    obj.name, obj.description, obj.is_active, obj.leader_id = name, description, is_active, leader_id
    after = _department_snapshot(obj)
    if before != after:
        obj.save()
        _audit(actor, user, "organization.department.created" if before is None else "organization.department.updated",
               obj, before, after, reason, "department")
    return obj


@transaction.atomic
def save_role(*, actor_user, actor_employee, name, description, is_active, reason,
              code=None, role_id=None, department_id=None, version=None):
    _lock_provisioning()
    user, actor = _fresh_manager(actor_user, actor_employee)
    reason = _text(reason, 500, "reason")
    name = _text(name, 120, "name")
    description = _text(description, 4000, "description", required=False)
    if type(is_active) is not bool:
        raise EmployeeManagementError("Invalid role status.")
    if role_id is None:
        code = _code(code, 80)
        if InternalRole.objects.filter(code__iexact=code).exists():
            raise EmployeeManagementError("Role identifier already exists.")
        department = Department.objects.filter(pk=department_id, is_active=True).first() if department_id else None
        if department_id is not None and department is None:
            raise EmployeeManagementError("Choose an active department.")
        _authorize_protected(user, actor, department)
        obj = InternalRole(code=code, department=department, is_executive=False)
        before = None
    else:
        obj = InternalRole.objects.select_for_update().get(pk=role_id)
        if not can_edit_role(user, actor, obj):
            raise PermissionError("This role is protected from workspace edits.")
        _check_version(obj, version)
        if code is not None and code != obj.code:
            raise EmployeeManagementError("Role identifiers are immutable.")
        if department_id is not None and department_id != obj.department_id:
            raise EmployeeManagementError("Role department is immutable; create a new role instead.")
        before = _role_snapshot(obj)
        if is_active != obj.is_active:
            if obj.employees.exclude(status=EmployeeProfile.Status.TERMINATED).exists():
                raise EmployeeManagementError("Resolve non-terminated employee assignments before changing role status.")
            if is_active and obj.department_id and not obj.department.is_active:
                raise EmployeeManagementError("Reactivate the department before activating this role.")
    obj.name, obj.description, obj.is_active = name, description, is_active
    after = _role_snapshot(obj)
    if before != after:
        obj.save()
        _audit(actor, user, "organization.role.created" if before is None else "organization.role.updated",
               obj, before, after, reason, "internal_role")
    return obj


@transaction.atomic
def change_reporting_manager(*, actor_user, actor_employee, employee_id, manager_id, reason, version):
    _lock_provisioning()
    user, actor = _fresh_manager(actor_user, actor_employee)
    reason = _text(reason, 500, "reason")
    target = EmployeeProfile.objects.select_for_update().get(pk=employee_id)
    target = EmployeeProfile.objects.select_related("user", "department", "role").get(pk=target.pk)
    if not can_manage_employee_target(user, target, actor):
        raise PermissionError("You cannot manage this employee.")
    _check_version(target, version)
    manager = EmployeeProfile.objects.filter(pk=manager_id).first() if manager_id is not None else None
    if manager_id is not None and manager is None:
        raise EmployeeManagementError("Choose an existing eligible manager.")
    manager = _manager_assignment(manager, target.pk)
    before = {"manager_id": target.manager_id}
    after = {"manager_id": manager.pk if manager else None}
    if before != after:
        target.manager = manager
        target.save(update_fields=["manager", "updated_at"])
        _audit(actor, user, "employee.manager.updated", target, before, after, reason, "employee_profile")
    return target

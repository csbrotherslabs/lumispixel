import logging
from datetime import timedelta
import hashlib
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from apps.notifications.email_delivery import public_url, queue_transactional_email
from apps.accounts.recovery import password_reset_state
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.html import escape
from django.utils.http import urlsafe_base64_encode



from .access import Capability, eligible_employee, has_capability
from .governance import record_audit
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole

logger = logging.getLogger(__name__)
User = get_user_model()


class EmployeeManagementError(ValueError):
    pass


class EmployeeInvitationError(RuntimeError):
    pass


def is_employee_manager(user, employee=None):
    return has_capability(user, Capability.EMPLOYEE_MANAGE, employee)


def can_assign_executive_role(user, employee=None):
    return has_capability(user, Capability.EMPLOYEE_ASSIGN_EXECUTIVE, employee)


def _privileged_assignment(department, role):
    return bool((department and department.code in {"executive", "human-resources", "trust-safety"})
                or (role and (role.is_executive or
                    (role.department_id and role.department.code in {"executive", "human-resources", "trust-safety"}))))


def can_manage_employee_target(user, target, actor=None):
    if not is_employee_manager(user, actor) or target.user_id == user.pk:
        return False
    if user.is_superuser:
        return True
    if target.user.is_superuser or target.user.is_staff:
        return False
    return (not _privileged_assignment(target.department, target.role)
            or can_assign_executive_role(user, actor))


def _fresh_manager(user, actor):
    if not getattr(user, "is_authenticated", False) or not getattr(user, "pk", None):
        raise PermissionError("Employee management access is required.")
    fresh = User.objects.filter(pk=user.pk).first()
    if fresh is None:
        raise PermissionError("Employee management access is required.")
    profile = EmployeeProfile.objects.select_related("user", "department", "role").filter(user_id=fresh.pk).first()
    if actor is not None and (profile is None or profile.pk != actor.pk):
        raise PermissionError("Employee actor does not match the authenticated account.")
    if not is_employee_manager(fresh, profile):
        raise PermissionError("Employee management access is required.")
    return fresh, profile


def _lock_provisioning():
    # Serialize cooperating workspace provisioning commands, including graph
    # changes. The seeded Executive department is the stable lock row.
    # Administrative/bootstrap writers outside this service are not covered.
    if not Department.objects.select_for_update().filter(code="executive").first():
        raise EmployeeManagementError("Employee provisioning is unavailable: missing organization configuration.")


def _assignment(department, role, *, active, actor_user, actor_employee):
    department = Department.objects.filter(pk=getattr(department, "pk", None)).first()
    role = InternalRole.objects.select_related("department").filter(pk=getattr(role, "pk", None)).first()
    if active and (not department or not role or not department.is_active or not role.is_active):
        raise EmployeeManagementError("Active employees require an active department and internal role.")
    if role and role.department_id and role.department_id != getattr(department, "pk", None):
        raise EmployeeManagementError("The role belongs to a different department.")
    if _privileged_assignment(department, role) and not can_assign_executive_role(actor_user, actor_employee):
        raise PermissionError("Only Executive or a superuser may assign protected organizational privileges.")
    return department, role


def _manager_assignment(manager, employee_id=None):
    if manager is None:
        return None
    manager = EmployeeProfile.objects.select_related("user", "role", "department").filter(pk=manager.pk).first()
    if not eligible_employee(manager):
        raise EmployeeManagementError("Choose an eligible active manager.")
    # Follow the entire existing chain; reject both new and preexisting cycles.
    links = dict(EmployeeProfile.objects.order_by().values_list("pk", "manager_id"))
    seen = {employee_id} if employee_id is not None else set()
    current = manager.pk
    while current is not None:
        if current in seen:
            raise EmployeeManagementError("This reporting relationship would create or extend a management cycle.")
        seen.add(current)
        current = links.get(current)
    return manager


def _employee_snapshot(employee):
    return {"employee_id": employee.employee_id, "email": employee.user.email, "first_name": employee.user.first_name, "last_name": employee.user.last_name, "title": employee.title, "department": employee.department.code if employee.department_id else None, "role": employee.role.code if employee.role_id else None, "manager": employee.manager.employee_id if employee.manager_id else None, "status": employee.status, "hire_date": employee.hire_date.isoformat() if employee.hire_date else None}


def create_employee(*, actor_user, actor_employee, email, first_name, last_name, employee_id, title="", department=None, role=None, manager=None, hire_date=None):
    email = User.objects.normalize_email(email)
    if not email:
        raise EmployeeManagementError("Email is required.")
    with transaction.atomic():
        _lock_provisioning()
        actor_user, actor_employee = _fresh_manager(actor_user, actor_employee)
        department, role = _assignment(department, role, active=True,
            actor_user=actor_user, actor_employee=actor_employee)
        if _privileged_assignment(department, role):
            raise EmployeeManagementError("Provision an ordinary employee first, then request a governed privileged assignment.")
        manager = _manager_assignment(manager)
        user = User.objects.select_for_update().filter(email__iexact=email).first()
        created_user = user is None
        if user is None:
            user = User(email=email, first_name=first_name, last_name=last_name, primary_role=User.PrimaryRole.CLIENT, last_active_workspace=User.Workspace.OPERATIONS, account_status=User.AccountStatus.ACTIVE, email_verified=True, email_verified_at=timezone.now(), is_active=True)
            user.set_unusable_password()
            user.save()
        else:
            if user.pk == actor_user.pk:
                raise PermissionError("You cannot provision your own employee access.")
            if user.is_superuser or user.is_staff:
                raise PermissionError("Administrative accounts require the trusted maintenance workflow.")
            if not user.can_login or not user.email_verified or not user.has_usable_password():
                raise EmployeeManagementError("Existing accounts must have a verified email, usable password and eligible sign-in status before linking.")
            if hasattr(user, "employee_profile"):
                raise EmployeeManagementError("This LumisPixel account is already linked to an employee.")
            changed = []
            if first_name and not user.first_name:
                user.first_name = first_name; changed.append("first_name")
            if last_name and not user.last_name:
                user.last_name = last_name; changed.append("last_name")
            if changed:
                changed.append("updated_at"); user.save(update_fields=changed)
        employee = EmployeeProfile.objects.create(user=user, employee_id=employee_id, title=title, department=department, role=role, manager=manager, status=EmployeeProfile.Status.ACTIVE, hire_date=hire_date)
        record_audit(actor=actor_employee, category=InternalAuditEvent.Category.EMPLOYEE, action="employee.created", target_type="employee_profile", target_id=employee.employee_id, summary=f"Added employee {user.display_name}", reason="Employee provisioning", metadata={"actor_user_id": str(actor_user.pk), "superuser": actor_user.is_superuser, "created_user_account": created_user, "employee": _employee_snapshot(employee)})
        return employee, created_user


def update_employee(*, employee, actor_user, actor_employee, first_name, last_name, title, department, role, manager, status, hire_date, reason):
    if not reason.strip():
        raise EmployeeManagementError("A reason for the employee change is required.")
    with transaction.atomic():
        _lock_provisioning()
        actor_user, actor_employee = _fresh_manager(actor_user, actor_employee)
        # Lock only the EmployeeProfile row. PostgreSQL rejects FOR UPDATE when
        # select_related() adds LEFT OUTER JOINs for nullable relations such as
        # department, role, or manager. Related objects can be loaded after the
        # row lock without attempting to lock the nullable side of those joins.
        locked = EmployeeProfile.objects.select_for_update().get(pk=employee.pk)
        locked = EmployeeProfile.objects.select_related("user", "department", "role", "manager").get(pk=locked.pk)
        if locked.user_id == actor_user.pk:
            raise EmployeeManagementError("You cannot modify your own employee record through personnel management.")
        if not can_manage_employee_target(actor_user, locked, actor_employee):
            raise PermissionError("You are not authorized to manage this employee.")
        if status not in EmployeeProfile.Status.values:
            raise EmployeeManagementError("Invalid employee status.")
        department, role = _assignment(department, role, active=status == EmployeeProfile.Status.ACTIVE,
            actor_user=actor_user, actor_employee=actor_employee)
        if (status, getattr(department, "pk", None), getattr(role, "pk", None)) != (locked.status, locked.department_id, locked.role_id):
            raise EmployeeManagementError("Status and assignment changes require an approved employee access request.")
        if status == EmployeeProfile.Status.ACTIVE and not locked.user.can_login:
            raise EmployeeManagementError("This account is not eligible to sign in.")
        manager = _manager_assignment(manager, locked.pk)
        # Leadership is an organizational relationship, never a permission grant.
        # Preserve the relationship invariant across ordinary personnel edits.
        led = Department.objects.filter(leader_id=locked.pk)
        if led.exists() and (status != EmployeeProfile.Status.ACTIVE
                or not locked.user.can_login or not department or not role
                or not department.is_active or not role.is_active
                or led.exclude(pk=department.pk).exists()):
            raise EmployeeManagementError("Reassign or clear department leadership before changing this employee's eligibility or department.")
        before = _employee_snapshot(locked)
        user = locked.user; user.first_name = first_name; user.last_name = last_name; user.save(update_fields=["first_name", "last_name", "updated_at"])
        locked.title = title; locked.department = department; locked.role = role; locked.manager = manager; locked.status = status; locked.hire_date = hire_date
        locked.save(update_fields=["title", "department", "role", "manager", "status", "hire_date", "updated_at"])
        after = _employee_snapshot(locked)
        record_audit(actor=actor_employee, category=InternalAuditEvent.Category.EMPLOYEE, action="employee.updated", target_type="employee_profile", target_id=locked.employee_id, summary=f"Updated employee {user.display_name}", reason=reason, metadata={"actor_user_id": str(actor_user.pk), "superuser": actor_user.is_superuser, "before": before, "after": after})
        return locked


def _check_invitation(request, employee):
    if not eligible_employee(employee):
        raise EmployeeInvitationError("Only active, eligible employees can receive access invitations.")
    if request is not None:
        try:
            user, actor = _fresh_manager(request.user, getattr(request, "employee_profile", None))
        except PermissionError as exc:
            raise EmployeeInvitationError("Employee management access is required.") from exc
        if not can_manage_employee_target(user, employee, actor):
            raise EmployeeInvitationError("You are not authorized to invite this employee.")


def send_employee_invitation(request, employee, *, created_user=False):
    """Persist the requested communication before attempting rendering/queueing."""
    from apps.notifications.intents import require_email
    with transaction.atomic():
        _lock_provisioning()
        employee = EmployeeProfile.objects.select_for_update().get(pk=employee.pk)
        employee = EmployeeProfile.objects.select_related("user", "department", "role").get(pk=employee.pk)
        _check_invitation(request, employee)
        event_key = f"employee.invite:{employee.pk}:{uuid4().hex}"
        recipient = employee.user.email
        require_email(event_key=event_key, recipients=[recipient], kind="employee.invite")
    try:
        return _queue_employee_invitation(request, employee, event_key=event_key, recipient=recipient)
    except Exception as exc:
        raise EmployeeInvitationError("Employee access was not changed, but the invitation could not be queued.") from exc


@transaction.atomic
def _queue_employee_invitation(request, employee, *, event_key, recipient):
    _lock_provisioning()
    employee = EmployeeProfile.objects.select_for_update().get(pk=employee.pk)
    employee = EmployeeProfile.objects.select_related("user", "department", "role").get(pk=employee.pk)
    _check_invitation(request, employee)
    user = employee.user
    if user.email.casefold() != recipient.casefold():
        raise EmployeeInvitationError("Employee recipient changed; request a new invitation.")
    setup = not user.has_usable_password()
    deadline = timezone.now() + timedelta(hours=24)
    if setup:
        from .employee_setup import make_setup_token
        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = make_setup_token(employee, event_key)
        action_url = public_url(reverse("accounts:employee-setup-confirm", kwargs={"uidb64": uidb64, "token": token}))
        action_label = "Set your password"; guidance = "Use the secure link below to choose a password, then sign in to LumisPixel Internal."
    else:
        action_url = public_url(reverse("accounts:login")); action_label = "Sign in to LumisPixel"; guidance = "Your existing LumisPixel account now has employee access. Sign in with your current credentials."
    subject = "You've been added to LumisPixel Internal"
    body = f"Hi {user.first_name or 'there'},\n\nYou've been added to LumisPixel Internal as {employee.title or 'a LumisPixel employee'}.\n{guidance}\n\n{action_label}: {action_url}\n\nIf you were not expecting this invitation, contact a LumisPixel administrator."
    from django.template.loader import render_to_string
    html = render_to_string("email/employee_invitation.html", {
        "first_name": user.first_name or "there",
        "employee_title": employee.title or "a LumisPixel employee",
        "guidance": guidance, "action_url": action_url, "action_label": action_label,
    })
    try:
        delivery = queue_transactional_email(
            event_key=event_key,
            subject=subject, plain_body=body, html_body=html, recipients=[user.email],
            sensitive=True, expires_at=deadline, lifecycle_kind="employee.invite",
            lifecycle_context={"employee_id": employee.pk, "user_id": str(user.pk),
                "setup": setup, "state": password_reset_state(user),
                "title": employee.title, "role_id": employee.role_id, "department_id": employee.department_id},
            supersession_scope=f"employee.invite:{employee.pk}",
        )
        if not delivery:
            raise ValueError("Missing recipient")
        record_audit(actor=getattr(request, "employee_profile", None), category="employee",
            action="employee.invitation.queued", target_type="employee_profile", target_id=employee.employee_id,
            summary="Queued employee access email", metadata={"delivery_id": delivery.pk})
        return delivery
    except Exception as exc:
        logger.error("Employee invitation could not be queued")
        raise EmployeeInvitationError("Employee access was not changed, but the invitation could not be queued.") from exc

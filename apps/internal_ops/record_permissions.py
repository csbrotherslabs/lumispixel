"""Employee directory and system monitoring record scopes."""
from django.contrib.auth import get_user_model
from django.db.models import F, Q
from django.db.models.fields.json import KeyTextTransform

from .access import Capability, can_enter_internal, eligible_employee, has_capability, system_alert_prefixes
from .models import EmployeeProfile, InternalAuditEvent, SystemAlert


def directory_eligibility():
    # Mirror the account and assignment eligibility policy in SQL.
    # Keep this in sync with User.can_login and access.eligible_employee.
    User = get_user_model()
    return Q(
        status=EmployeeProfile.Status.ACTIVE,
        user__is_active=True,
        user__account_status__in=(User.AccountStatus.ACTIVE,
                                  User.AccountStatus.PENDING_EMAIL_VERIFICATION,
                                  User.AccountStatus.RESTRICTED),
        role__is_active=True,
        department__is_active=True,
    ) & (Q(role__department__isnull=True) | Q(role__department_id=F("department_id")))


def visible_employees(user):
    employees = EmployeeProfile.objects.all()
    profile = getattr(user, "employee_profile", None) if user.is_authenticated else None
    if not can_enter_internal(user, profile):
        return employees.none()
    if has_capability(user, Capability.EMPLOYEE_MANAGE, profile):
        return employees
    return employees.filter(directory_eligibility())


def can_view_employee_private(user, target, profile=None):
    if profile is None and user.is_authenticated:
        profile = getattr(user, "employee_profile", None)
    return can_enter_internal(user, profile) and (
        target.user_id == user.pk or has_capability(user, Capability.EMPLOYEE_MANAGE, profile)
    )


def directory_manager_visible(user, manager, profile=None):
    return bool(manager and (has_capability(user, Capability.EMPLOYEE_MANAGE, profile)
                             or eligible_employee(manager)))


def visible_system_alerts(user, profile=None):
    alerts = SystemAlert.objects.all()
    prefixes = system_alert_prefixes(user, profile)
    if prefixes is None:
        return alerts
    condition = Q(pk__in=[])
    for prefix in prefixes:
        condition |= Q(key__startswith=prefix)
    return alerts.filter(condition)


def scope_employee_system_audit(user, events):
    profile = getattr(user, "employee_profile", None) if user.is_authenticated else None
    if not can_enter_internal(user, profile):
        return events.none()
    if not has_capability(user, Capability.EMPLOYEE_MANAGE, profile):
        employee_event = Q(category=InternalAuditEvent.Category.EMPLOYEE) | Q(target_type="employee_profile")
        # Only personnel managers see employee change histories. Ordinary
        # employees see their own private access fields in their profile.
        events = events.exclude(employee_event)
    prefixes = system_alert_prefixes(user, profile)
    if prefixes is None:
        return events
    system_event = Q(category=InternalAuditEvent.Category.SYSTEM) | Q(target_type__in=("system_alert", "system_monitor", "system_incident", "system_maintenance"))
    permitted = Q(pk__in=[])
    for prefix in prefixes:
        permitted |= Q(target_type="system_alert", _scoped_alert_key__startswith=prefix)
        if has_capability(user, Capability.SYSTEM_INCIDENT_READ, profile):
            permitted |= Q(target_type__in=("system_incident", "system_maintenance"), _scoped_alert_key__startswith=prefix)
    if has_capability(user, Capability.SYSTEM_RUN_CHECKS, profile) and profile is not None:
        permitted |= Q(target_type="system_monitor", actor_id=profile.pk, action__in=("internal.system.checks.run", "internal.system.checks.request"))
    return events.alias(_scoped_alert_key=KeyTextTransform("alert_key", "metadata")).filter(~system_event | permitted)

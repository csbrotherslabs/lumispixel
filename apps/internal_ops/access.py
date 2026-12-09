"""Internal workspace entry policy.

Employee account state alone is not authorization. Require an active, consistent
organizational assignment. A Django superuser retains the existing administrative
entry path, but an inactive account never receives workspace access.
Capabilities below explicitly authorize selected operations; entry alone does not grant them.
"""

from enum import StrEnum


def eligible_employee(profile):
    return bool(
        profile
        and profile.user.is_active
        and profile.can_access_internal
        and profile.role_id
        and profile.role.is_active
        and profile.department_id
        and profile.department.is_active
        and (profile.role.department_id is None
             or profile.role.department_id == profile.department_id)
    )


def can_enter_internal(user, profile=None):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    return bool(profile and profile.user_id == user.pk and eligible_employee(profile))



class Capability(StrEnum):
    SUPPORT_MANAGE = "support.manage"
    EMPLOYEE_MANAGE = "employee.manage"
    EMPLOYEE_ASSIGN_EXECUTIVE = "employee.assign_executive"
    AUTOMATION_READ = "automation.read"
    AUTOMATION_RETRY = "automation.retry"
    EMAIL_READ = "email.read"
    EMAIL_MANAGE = "email.manage"
    SYSTEM_RUN_CHECKS = "system.run_checks"
    SYSTEM_ALERT_SUPPORT = "system.alert.support"
    SYSTEM_ALERT_PLATFORM = "system.alert.platform"
    SYSTEM_ALERT_ANY = "system.alert.any"


# Preserve the existing superuser-only automation/email boundary. Unknown
# capabilities never receive a grant, even for a superuser.
_DEPARTMENT_GRANTS = {
    "customer-support": frozenset({Capability.SUPPORT_MANAGE, Capability.SYSTEM_ALERT_SUPPORT}),
    "human-resources": frozenset({Capability.EMPLOYEE_MANAGE}),
    "executive": frozenset({Capability.EMPLOYEE_MANAGE, Capability.EMPLOYEE_ASSIGN_EXECUTIVE,
                            Capability.SYSTEM_RUN_CHECKS, Capability.SYSTEM_ALERT_ANY}),
    "engineering": frozenset({Capability.SYSTEM_RUN_CHECKS, Capability.SYSTEM_ALERT_PLATFORM}),
}
_EXECUTIVE_ROLE_GRANTS = frozenset({
    Capability.EMPLOYEE_MANAGE, Capability.EMPLOYEE_ASSIGN_EXECUTIVE,
    Capability.SUPPORT_MANAGE, Capability.SYSTEM_RUN_CHECKS, Capability.SYSTEM_ALERT_ANY,
})


def has_capability(user, capability, profile=None):
    try:
        capability = Capability(capability)
    except (ValueError, TypeError):
        return False
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    if profile is None:
        profile = getattr(user, "employee_profile", None)
    if not can_enter_internal(user, profile):
        return False
    if profile.role.is_executive and capability in _EXECUTIVE_ROLE_GRANTS:
        return True
    return capability in _DEPARTMENT_GRANTS.get(profile.department.code, ())


def can_manage_system_alert(user, alert, profile=None):
    if has_capability(user, Capability.SYSTEM_ALERT_ANY, profile):
        return True
    if alert.key.startswith("support."):
        return has_capability(user, Capability.SYSTEM_ALERT_SUPPORT, profile)
    if alert.key.startswith("platform."):
        return has_capability(user, Capability.SYSTEM_ALERT_PLATFORM, profile)
    return False

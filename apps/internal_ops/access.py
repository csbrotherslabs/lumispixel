"""Internal workspace entry policy.

Employee account state alone is not authorization. Require an active, consistent
organizational assignment. A Django superuser retains the existing administrative
entry path, but an inactive account never receives workspace access.
Capabilities below explicitly authorize selected operations; entry alone does not grant them.
"""

from enum import StrEnum

from django.core.exceptions import PermissionDenied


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
    # Lifecycle status is authoritative even when a legacy writer leaves
    # is_active=True. Apply this before the administrative shortcut.
    if not user.is_authenticated or not user.can_login:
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
    SYSTEM_INCIDENT_READ = "system.incident.read"
    SYSTEM_INCIDENT_MANAGE = "system.incident.manage"
    SYSTEM_INCIDENT_ASSIGN = "system.incident.assign"
    SYSTEM_INCIDENT_RESOLVE = "system.incident.resolve"
    SYSTEM_MAINTENANCE_MANAGE = "system.maintenance.manage"
    REPORTING_READ = "reporting.read"
    REPORTING_GENERATE = "reporting.generate"
    REPORTING_EXPORT = "reporting.export"
    REPORTING_SCHEDULE_MANAGE = "reporting.schedule.manage"
    REPORTING_DISTRIBUTION_MANAGE = "reporting.distribution.manage"
    REPORTING_RECOVERY_MANAGE = "reporting.recovery.manage"
    GROWTH_READ = "growth.read"
    CUSTOMER_READ = "customer.read"
    CUSTOMER_PRIVATE_READ = "customer.private_read"
    CUSTOMER_SECURITY_READ = "customer.security_read"
    CUSTOMER_NOTES_READ = "customer.notes_read"
    CUSTOMER_NOTES_WRITE = "customer.notes_write"
    CUSTOMER_LIFECYCLE_REQUEST = "customer.lifecycle_request"
    CUSTOMER_LIFECYCLE_EXECUTE = "customer.lifecycle_execute"
    CUSTOMER_VERIFICATION_ASSIST = "customer.verification_assist"
    CUSTOMER_SEGMENTS_READ = "customer.segments_read"
    PHOTOGRAPHER_READ = "photographer.read"
    AI_READ = "ai.read"
    STORAGE_READ = "storage.read"
    INFRASTRUCTURE_COST_READ = "infrastructure.cost.read"
    BILLING_READ = "billing.read"
    FINANCE_PLATFORM_READ = "finance.platform.read"
    FINANCE_PHOTOGRAPHER_AGGREGATE_READ = "finance.photographer.aggregate_read"
    APPROVAL_READ_ALL = "approval.read_all"
    AUDIT_EXPORT = "audit.export"
    IW13_SECURITY_READ = "iw13.security.read"
    IW13_SECURITY_MANAGE = "iw13.security.manage"
    IW13_SAFETY_REFER = "iw13.safety.refer"
    IW13_SAFETY_READ = "iw13.safety.read"
    IW13_SAFETY_MANAGE = "iw13.safety.manage"
    IW13_PRIVACY_READ = "iw13.privacy.read"
    IW13_PRIVACY_MANAGE = "iw13.privacy.manage"
    IW13_COMPLIANCE_READ = "iw13.compliance.read"
    IW13_COMPLIANCE_MANAGE = "iw13.compliance.manage"
    IW13_CASE_ASSIGN = "iw13.case.assign"
    IW13_EVIDENCE_READ = "iw13.evidence.read"
    IW13_EVIDENCE_LINK = "iw13.evidence.link"
    IW13_REMEDIATION_REQUEST = "iw13.remediation.request"
    IW13_REMEDIATION_REVIEW = "iw13.remediation.review"


# Preserve the existing superuser-only automation/email boundary. Unknown
# capabilities never receive a grant, even for a superuser.
_DEPARTMENT_GRANTS = {
    # Explicit department grants only. No general Executive/engineering/
    # support access to private case records. Case assignment is independent.
    "trust-safety": frozenset({
        Capability.IW13_SECURITY_READ, Capability.IW13_SECURITY_MANAGE,
        Capability.IW13_SAFETY_READ, Capability.IW13_SAFETY_MANAGE,
        Capability.IW13_PRIVACY_READ, Capability.IW13_PRIVACY_MANAGE,
        Capability.IW13_COMPLIANCE_READ, Capability.IW13_COMPLIANCE_MANAGE,
        Capability.IW13_EVIDENCE_READ, Capability.IW13_EVIDENCE_LINK,
        Capability.IW13_REMEDIATION_REQUEST,
    }),
    "customer-support": frozenset({Capability.IW13_SAFETY_REFER, Capability.SUPPORT_MANAGE, Capability.SYSTEM_ALERT_SUPPORT, Capability.CUSTOMER_READ,
        Capability.CUSTOMER_NOTES_READ, Capability.CUSTOMER_NOTES_WRITE,
        Capability.CUSTOMER_LIFECYCLE_REQUEST, Capability.CUSTOMER_SEGMENTS_READ, Capability.PHOTOGRAPHER_READ}),
    "ai-operations": frozenset({Capability.AI_READ, Capability.STORAGE_READ}),
    "finance": frozenset({Capability.AI_READ, Capability.BILLING_READ, Capability.FINANCE_PLATFORM_READ,
                          Capability.INFRASTRUCTURE_COST_READ,
                          Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ}),
    "human-resources": frozenset({Capability.EMPLOYEE_MANAGE}),
    "executive": frozenset({Capability.GROWTH_READ, Capability.IW13_REMEDIATION_REVIEW, Capability.EMPLOYEE_MANAGE, Capability.EMPLOYEE_ASSIGN_EXECUTIVE,
                            Capability.SYSTEM_RUN_CHECKS, Capability.SYSTEM_ALERT_ANY, Capability.SYSTEM_INCIDENT_READ, Capability.SYSTEM_INCIDENT_MANAGE, Capability.SYSTEM_INCIDENT_ASSIGN, Capability.SYSTEM_INCIDENT_RESOLVE, Capability.SYSTEM_MAINTENANCE_MANAGE,
                            Capability.CUSTOMER_READ, Capability.CUSTOMER_PRIVATE_READ, Capability.CUSTOMER_SECURITY_READ,
                            Capability.CUSTOMER_NOTES_READ, Capability.CUSTOMER_NOTES_WRITE, Capability.CUSTOMER_LIFECYCLE_REQUEST,
                            Capability.CUSTOMER_SEGMENTS_READ, Capability.PHOTOGRAPHER_READ, Capability.AI_READ, Capability.STORAGE_READ, Capability.BILLING_READ,
                            Capability.FINANCE_PLATFORM_READ, Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ,
                            Capability.INFRASTRUCTURE_COST_READ, Capability.APPROVAL_READ_ALL, Capability.AUDIT_EXPORT}),
    "engineering": frozenset({Capability.SYSTEM_RUN_CHECKS, Capability.SYSTEM_ALERT_PLATFORM, Capability.SYSTEM_INCIDENT_READ, Capability.SYSTEM_INCIDENT_MANAGE, Capability.SYSTEM_INCIDENT_ASSIGN, Capability.SYSTEM_INCIDENT_RESOLVE, Capability.SYSTEM_MAINTENANCE_MANAGE, Capability.STORAGE_READ}),
}
_EXECUTIVE_ROLE_GRANTS = frozenset({
    Capability.EMPLOYEE_MANAGE, Capability.EMPLOYEE_ASSIGN_EXECUTIVE,
    Capability.SUPPORT_MANAGE, Capability.SYSTEM_RUN_CHECKS, Capability.SYSTEM_ALERT_ANY, Capability.SYSTEM_INCIDENT_READ, Capability.SYSTEM_INCIDENT_MANAGE, Capability.SYSTEM_INCIDENT_ASSIGN, Capability.SYSTEM_INCIDENT_RESOLVE, Capability.SYSTEM_MAINTENANCE_MANAGE,
    Capability.CUSTOMER_READ, Capability.CUSTOMER_PRIVATE_READ, Capability.CUSTOMER_SECURITY_READ,
    Capability.CUSTOMER_NOTES_READ, Capability.CUSTOMER_NOTES_WRITE, Capability.CUSTOMER_LIFECYCLE_REQUEST,
    Capability.CUSTOMER_SEGMENTS_READ, Capability.PHOTOGRAPHER_READ, Capability.AI_READ, Capability.STORAGE_READ, Capability.BILLING_READ,
    Capability.FINANCE_PLATFORM_READ, Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ,
    Capability.INFRASTRUCTURE_COST_READ, Capability.APPROVAL_READ_ALL, Capability.AUDIT_EXPORT,
})


def assignment_capabilities(department, role):
    """Ordinary assignment grants; no account, superuser or record-scope claims."""
    if (not department or not role or not department.is_active or not role.is_active
            or (role.department_id is not None and role.department_id != department.pk)):
        return frozenset()
    grants = _DEPARTMENT_GRANTS.get(department.code, frozenset())
    # Reporting entry/admission never widens source-domain access. Export,
    # schedule, distribution and recovery receive no ordinary grant in Batch A.
    if department.code in {"executive", "finance", "engineering", "ai-operations",
                           "customer-support", "trust-safety"}:
        grants |= frozenset({Capability.REPORTING_READ, Capability.REPORTING_GENERATE})
    return grants | _EXECUTIVE_ROLE_GRANTS if role.is_executive else grants


def has_capability(user, capability, profile=None):
    try:
        capability = Capability(capability)
    except (ValueError, TypeError):
        return False
    if not user.is_authenticated or not user.can_login:
        return False
    if user.is_superuser:
        return True
    if profile is None:
        profile = getattr(user, "employee_profile", None)
    if not can_enter_internal(user, profile):
        return False
    return capability in assignment_capabilities(profile.department, profile.role)


def system_alert_prefixes(user, profile=None):
    """None means all namespaces; an empty tuple means none."""
    if has_capability(user, Capability.SYSTEM_ALERT_ANY, profile):
        return None
    prefixes = []
    if has_capability(user, Capability.SYSTEM_ALERT_SUPPORT, profile):
        prefixes.append("support.")
    if has_capability(user, Capability.SYSTEM_ALERT_PLATFORM, profile):
        prefixes.append("platform.")
    return tuple(prefixes)


def can_view_system_key(user, key, profile=None):
    prefixes = system_alert_prefixes(user, profile)
    return prefixes is None or (isinstance(key, str) and key.startswith(prefixes))


def can_manage_system_alert(user, alert, profile=None):
    return can_view_system_key(user, alert.key, profile)


def can_view_system(user, profile=None):
    prefixes = system_alert_prefixes(user, profile)
    return prefixes is None or bool(prefixes)



# Presentation and server-side module gates use the same capability identifiers.
MODULE_CAPABILITIES = {
    "reporting": Capability.REPORTING_READ,
    "customers": Capability.CUSTOMER_READ,
    "ai_operations": Capability.AI_READ,
    "storage_operations": Capability.STORAGE_READ,
    "billing_operations": Capability.BILLING_READ,
    "infrastructure_economics": Capability.INFRASTRUCTURE_COST_READ,
    "automation_center": Capability.AUTOMATION_READ,
}


def module_access(user, profile):
    grants = {name: has_capability(user, cap, profile)
              for name, cap in MODULE_CAPABILITIES.items()}
    # These workspaces are entry-accessible today; records/actions inside them
    # retain their existing scoped authorization. State this explicitly for
    # navigation instead of granting unknown module keys by fallback.
    entry = can_enter_internal(user, profile)
    grants.update(dict.fromkeys(("dashboard", "tickets", "employees", "approvals", "audit"), entry))
    grants["reporting"] = bool(grants["reporting"] and user.can_login
        and user.account_status == user.AccountStatus.ACTIVE and user.email_verified
        and not user.required_password_reset)
    grants["system"] = can_view_system(user, profile)
    grants["trust_safety"] = bool(user.can_login and user.account_status == user.AccountStatus.ACTIVE
        and user.email_verified and not user.required_password_reset and any(has_capability(user, cap, profile)
        for cap in (Capability.IW13_SECURITY_READ, Capability.IW13_SAFETY_READ,
                    Capability.IW13_PRIVACY_READ, Capability.IW13_COMPLIANCE_READ)))
    grants["growth"] = bool(user.can_login and user.account_status == user.AccountStatus.ACTIVE
        and user.email_verified and not user.required_password_reset and all(has_capability(user, cap, profile)
        for cap in (Capability.GROWTH_READ, Capability.CUSTOMER_READ, Capability.PHOTOGRAPHER_READ)))
    grants["customer_segments"] = grants["customers"] and has_capability(user, Capability.CUSTOMER_SEGMENTS_READ, profile)
    grants["photographers"] = grants["customers"] and has_capability(user, Capability.PHOTOGRAPHER_READ, profile)
    return grants


def fresh_capability_actor(actor, *capabilities):
    """Reload trusted account and assignment; never accept a caller's profile."""
    from apps.accounts.models import User
    if not getattr(actor, "is_authenticated", False) or not getattr(actor, "pk", None):
        raise PermissionDenied
    current = User.objects.select_related("employee_profile__role", "employee_profile__department").filter(pk=actor.pk).first()
    if current is None or not capabilities or not all(has_capability(current, cap) for cap in capabilities):
        raise PermissionDenied
    return current


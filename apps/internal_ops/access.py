"""Internal workspace entry policy.

Employee account state alone is not authorization. Require an active, consistent
organizational assignment. A Django superuser retains the existing administrative
entry path, but an inactive account never receives workspace access.
This policy does not grant individual module or record permissions.
"""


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

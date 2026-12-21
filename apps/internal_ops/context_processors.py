from apps.core.public_performance import measure_public_phase

from .access import can_enter_internal


@measure_public_phase("internal_navigation")
def internal_workspace(request):
    if getattr(request, "_standalone_presentation", False):
        return {"can_access_internal_workspace": False}
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"can_access_internal_workspace": False}

    profile = getattr(request.user, "employee_profile", None)
    return {
        "can_access_internal_workspace": can_enter_internal(request.user, profile),
        "internal_employee_profile": profile,
    }

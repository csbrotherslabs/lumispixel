from apps.core.public_performance import measure_public_phase


@measure_public_phase("internal_navigation")
def internal_workspace(request):
    if getattr(request, "_standalone_presentation", False):
        return {"can_access_internal_workspace": False}
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"can_access_internal_workspace": False}

    profile = getattr(request.user, "employee_profile", None)
    return {
        "can_access_internal_workspace": bool(
            request.user.is_superuser or (profile and profile.can_access_internal)
        ),
        "internal_employee_profile": profile,
    }

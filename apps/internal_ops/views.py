from django.shortcuts import render
from django.http import Http404

from .decorators import internal_employee_required
from .dashboard_activity import activity_preview
from .models import Department, InternalAuditEvent
from .intelligence_dashboard import dashboard_intelligence
from .operational_priorities import SCOPES, operational_priorities
from django.views.decorators.http import require_safe


@internal_employee_required
@require_safe
def dashboard(request):
    profile = request.employee_profile
    if profile is not None:
        profile.record_access()

    InternalAuditEvent.objects.create(
        actor=profile,
        category=InternalAuditEvent.Category.ACCESS,
        action="internal.dashboard.view",
        target_type="internal_workspace",
        summary="Opened LumisPixel Internal",
        metadata={
            "user_id": str(request.user.pk),
            "superuser": request.user.is_superuser,
        },
    )

    if request.GET.get("view") == "priorities":
        scope = request.GET.get("scope", "visible")
        if scope not in SCOPES:
            raise Http404("Unknown operational scope.")
        request._standalone_presentation = True
        return render(request, "internal_ops/operational_priorities.html", {
            "priority_scope": scope,
            "priority_groups": operational_priorities(request.user, scope),
        })

    # Department catalog is visible to internal employees; headcount is not.
    departments = Department.objects.filter(is_active=True).order_by("name")
    intelligence = dashboard_intelligence(request.user, profile, request.GET.get("days"))
    department_cards = [
        {
            "name": department.name,
            "code": department.code,
            "description": department.description,
            "headcount": intelligence["department_counts"].get(department.pk),
        }
        for department in departments
    ]

    context = {
        "employee": profile,
        "is_internal_superuser": request.user.is_superuser,
        "intelligence": intelligence,
        "department_count": len(department_cards),
        "department_cards": department_cards,
        **activity_preview(request.user),
        "modules": [module for module in request.internal_visible_modules if module["key"] != "dashboard"],
    }
    request._standalone_presentation = True
    return render(request, "internal_ops/dashboard.html", context)
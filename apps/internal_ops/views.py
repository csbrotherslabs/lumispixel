from django.shortcuts import render
from django.http import Http404

from .decorators import internal_employee_required
from .dashboard_activity import activity_preview
from .models import Department, InternalAuditEvent
from .intelligence_dashboard import dashboard_intelligence
from .enterprise_controls import can_view_controls, enterprise_controls
from .operational_priorities import SCOPES, operational_priorities
from django.views.decorators.http import require_safe


@internal_employee_required
@require_safe
def dashboard(request):
    section = request.GET.get("view")
    # Authorize before access evidence or any configuration is loaded.
    controls = enterprise_controls(request.user) if section == "governance" else None
    priority_groups = None
    if section == "priorities":
        scope = request.GET.get("scope", "visible")
        if scope not in SCOPES:
            raise Http404("Unknown operational scope.")
        # Complete fresh authorization and the bounded read before recording
        # a successful section access. A rejected request must not look like
        # an authorized operational handoff.
        priority_groups = operational_priorities(request.user, scope)
    show_controls = can_view_controls(getattr(request, "_internal_read_actor", request.user))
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
            **({"section": section} if section in ("priorities", "governance") else {}),
        },
    )

    if controls is not None:
        request._standalone_presentation = True
        return render(request, "internal_ops/enterprise_controls.html", {
            "controls": controls, "show_governance_controls": True,
        })

    if section == "priorities":
        request._standalone_presentation = True
        return render(request, "internal_ops/operational_priorities.html", {
            "priority_scope": scope,
            "show_governance_controls": show_controls,
            "priority_groups": priority_groups,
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
        "show_governance_controls": show_controls,
        "is_internal_superuser": request.user.is_superuser,
        "intelligence": intelligence,
        "department_count": len(department_cards),
        "department_cards": department_cards,
        **activity_preview(request.user),
        "modules": [module for module in request.internal_visible_modules if module["key"] != "dashboard"],
    }
    request._standalone_presentation = True
    return render(request, "internal_ops/dashboard.html", context)
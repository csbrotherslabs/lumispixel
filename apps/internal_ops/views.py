from django.shortcuts import render
from django.utils import timezone

from .decorators import internal_employee_required
from .support_permissions import visible_audit_events
from .audit_permissions import project_events, summary_rows
from .models import Department, InternalAuditEvent
from .intelligence_dashboard import dashboard_intelligence
from django.views.decorators.http import require_safe


COMMAND_CENTER_MODULES = [
    {"name": "Customers", "icon": "bi-people", "description": "Account support, customer history, usage, and service operations.", "group": "Operations", "url_name": "internal_ops:customers"},
    {"name": "Tickets", "icon": "bi-ticket-perforated", "description": "Assigned work, queues, escalations, priorities, and SLAs.", "group": "Operations", "url_name": "internal_ops:tickets"},
    {"name": "Employees", "icon": "bi-person-badge", "description": "Organization, departments, roles, access, and employee records.", "group": "People", "url_name": "internal_ops:employees"},
    {"name": "AI Operations", "icon": "bi-stars", "description": "AI usage, processing health, costs, failures, and exceptions.", "group": "Intelligence", "url_name": "internal_ops:ai_operations"},
    {"name": "Storage", "icon": "bi-hdd-stack", "description": "Logical storage and usage operations.", "group": "Intelligence", "url_name": "internal_ops:storage_operations"},
    {"name": "Billing & Usage", "icon": "bi-credit-card", "description": "Plans, allowances, storage, credits, and customer economics.", "group": "Intelligence", "url_name": "internal_ops:billing_operations"},
    {"name": "Reports", "icon": "bi-graph-up-arrow", "description": "Executive, financial, operational, support, and growth intelligence.", "group": "Intelligence"},
    {"name": "Approvals", "icon": "bi-check2-square", "description": "Review authorized approval requests.", "group": "Governance", "url_name": "internal_ops:approvals"},
    {"name": "Audit", "icon": "bi-shield-check", "description": "Sensitive actions, access history, approvals, and compliance records.", "group": "Governance", "url_name": "internal_ops:audit"},
    {"name": "System", "icon": "bi-activity", "description": "Platform health, incidents, queues, integrations, and internal alerts.", "group": "Governance", "url_name": "internal_ops:system"},
]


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

    today = timezone.localdate()
    from datetime import datetime, time, timedelta
    start = timezone.make_aware(datetime.combine(today, time.min))
    end = timezone.make_aware(datetime.combine(today + timedelta(days=1), time.min))
    activity = visible_audit_events(request.user, InternalAuditEvent.objects.all())
    modules = [module for module in COMMAND_CENTER_MODULES
               if request.internal_module_access.get(module.get("url_name", "").split(":")[-1], True)]
    context = {
        "employee": profile,
        "is_internal_superuser": request.user.is_superuser,
        "intelligence": intelligence,
        "department_count": len(department_cards),
        "department_cards": department_cards,
        "recent_activity": project_events(summary_rows(activity).order_by("-created_at", "-pk")[:8], include_metadata=False),
        "activity_today": activity.filter(created_at__gte=start, created_at__lt=end).count(),
        "modules": modules + ([{"name": "Automation Center", "icon": "bi-gear", "description": "Platform job monitoring and recovery.", "group": "Governance", "url_name": "internal_ops:automation_center"}] if request.internal_module_access["automation_center"] else []),
    }
    request._standalone_presentation = True
    return render(request, "internal_ops/dashboard.html", context)
from django.contrib import messages
from django.db.models import Count, Q
from django.urls import reverse
from urllib.parse import urlencode
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .decorators import internal_employee_required
from .employee_forms import EmployeeCreateForm, EmployeeUpdateForm
from .employee_services import (
    EmployeeInvitationError,
    EmployeeManagementError,
    create_employee,
    can_manage_employee_target,
    is_employee_manager,
    send_employee_invitation,
    update_employee,
)
from .governance import actor_for_request, record_audit
from .audit_permissions import project_events, summary_rows, visible_audit_events
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole, ApprovalRequest
from .approval_permissions import visible_approvals
from .support_permissions import visible_tickets
from .employee_overview import (ACTIVE, SETUP_REQUIRED, filter_directory, workforce_totals,
                                invitation_summaries, profile_access)
from .record_permissions import (can_view_employee_private, directory_manager_visible, visible_employees)
from .access import eligible_employee
from .pagination import window


def _base_context(request, active_nav="employees"):
    employee = actor_for_request(request)
    return {
        "employee": employee,
        "is_internal_superuser": request.user.is_superuser,
        "active_nav": active_nav,
        "can_manage_employees": is_employee_manager(request.user, employee),
    }


@internal_employee_required
@require_http_methods(["GET", "HEAD"])
def employee_command(request):
    context = _base_context(request)
    if not context["can_manage_employees"]:
        return HttpResponseForbidden("Employee management access is required.")
    scope = visible_employees(request.user)
    totals = workforce_totals(scope)
    directory = reverse("internal_ops:employees")
    metrics = [
        ("Total employee records", totals["total_count"], "All employment statuses", {}),
        ("Active employment", totals["active_count"], "Employment status only", {"status": "active"}),
        ("Access eligible", totals["eligible_count"], "Organizational eligibility; not sign-in evidence", {"access": "eligible"}),
        ("Invited", totals["invited_count"], "Invited employment status", {"status": "invited"}),
        ("Password setup required", totals["setup_required_count"], "Active records with unusable password", {"onboarding": "setup_required"}),
        ("On leave", totals["leave_count"], "Internal access disabled by status", {"status": "leave"}),
        ("Suspended", totals["suspended_count"], "Internal access disabled by status", {"status": "suspended"}),
        ("Terminated", totals["terminated_count"], "Historical employee records", {"status": "terminated"}),
        ("Eligibility exceptions", totals["assignment_exception_count"], "Active but not organizationally eligible", {"access": "exception"}),
    ]
    distribution = list(scope.filter(ACTIVE).order_by().values("department__name", "department__code")
                        .annotate(count=Count("pk")).order_by("-count", "department__name", "department__code"))
    for row in distribution:
        row["url"] = directory + "?" + urlencode({"status": "active", "department": row["department__code"] or "unassigned"})
    recent = list(scope.filter(Q(status=EmployeeProfile.Status.INVITED) | (ACTIVE & SETUP_REQUIRED))
                  .select_related("user", "department").order_by("-created_at", "-pk")[:10])
    evidence = invitation_summaries(recent)
    for employee in recent:
        employee.invitation_summary = evidence.get(employee.pk)
    pending = visible_approvals(request.user).filter(kind=ApprovalRequest.Kind.EMPLOYEE_ACCESS,
                                                       status=ApprovalRequest.Status.PENDING)
    context.update({
        "people_tab": "overview", "metrics": [
            {"label": label, "value": value, "description": description,
             "url": directory + ("?" + urlencode(params) if params else "")}
            for label, value, description, params in metrics],
        "department_distribution": distribution,
        "active_department_count": Department.objects.filter(is_active=True).count(),
        "recent_onboarding": recent, "pending_access_count": pending.count(),
        "pending_access_approvals": list(pending.order_by("-created_at", "-pk").values("reference", "created_at")[:5]),
    })
    return render(request, "internal_ops/employees/command.html", context)


@internal_employee_required
@require_http_methods(["GET", "HEAD"])
def employee_list(request):
    context = _base_context(request)
    manager = context["can_manage_employees"]
    scope = visible_employees(request.user)
    employees, order, filters = filter_directory(request, scope, manager=manager)
    employees = employees.select_related("user", "department", "role", "manager__user", "manager__department", "manager__role")
    totals = workforce_totals(scope)
    if not manager:
        for key in ("invited_count", "suspended_count", "leave_count", "terminated_count",
                    "setup_required_count", "assignment_exception_count"):
            totals[key] = None
    rows, navigation = window(request, employees, order)
    for row in rows:
        row.show_private_access = can_view_employee_private(request.user, row, request.employee_profile)
        row.show_manager = directory_manager_visible(request.user, row.manager, request.employee_profile)
        row.can_manage_target = can_manage_employee_target(request.user, row, request.employee_profile)
    departments = Department.objects.filter(is_active=True)
    if manager:
        departments = Department.objects.filter(Q(is_active=True) | Q(pk__in=scope.order_by().values("department_id")))
    context.update({
        "people_tab": "directory", "employees": rows, "navigation": navigation,
        "departments": departments.annotate(employee_count=Count("employees", filter=Q(employees__in=scope))).order_by("name"),
        "roles": InternalRole.objects.filter(pk__in=scope.order_by().values("role_id")).select_related("department").order_by("name", "pk"),
        "status_choices": EmployeeProfile.Status.choices, **filters, **totals,
    })
    return render(request, "internal_ops/employees/list.html", context)


@internal_employee_required
@require_http_methods(["GET", "HEAD"])
def employee_detail(request, employee_id):
    scope = visible_employees(request.user)
    target = get_object_or_404(scope.select_related("user", "department", "role", "manager__user", "manager__department", "manager__role"), employee_id=employee_id)
    context = _base_context(request)
    private = can_view_employee_private(request.user, target, request.employee_profile)
    reports = scope.filter(manager=target).select_related("user", "department", "role")
    direct_reports, report_navigation = window(request, reports, ("pk",), key="cursor_reports")
    audit_events = []
    audit_navigation = {}
    if context["can_manage_employees"]:
        events = summary_rows(visible_audit_events(request.user, InternalAuditEvent.objects.all()).filter(
            category=InternalAuditEvent.Category.EMPLOYEE, target_type="employee_profile", target_id=target.employee_id))
        events, audit_navigation = window(request, events, ("-created_at", "-pk"), size=30, key="cursor_audit")
        audit_events = project_events(events, include_metadata=False)
    access_details = profile_access(target) if private else None
    context.update({
        "people_tab": "profile", "target_employee": target,
        "can_manage_target": can_manage_employee_target(request.user, target, request.employee_profile),
        "direct_reports": direct_reports, "direct_report_count": reports.count(), "report_navigation": report_navigation,
        "show_private_access": private,
        "show_manager": directory_manager_visible(request.user, target.manager, request.employee_profile),
        "target_has_internal_access": eligible_employee(target) or (target.user.is_superuser and target.user.is_active),
        "access_details": access_details,
        "invitation_summary": invitation_summaries([target]).get(target.pk) if private else None,
        "visible_ticket_count": visible_tickets(request.user).filter(assignee=target).count() if private else None,
        "audit_events": audit_events, "audit_navigation": audit_navigation,
    })
    return render(request, "internal_ops/employees/detail.html", context)


@internal_employee_required
@require_http_methods(["GET", "POST"])
def employee_create(request):
    employee = actor_for_request(request)
    if not is_employee_manager(request.user, employee):
        return HttpResponseForbidden("You do not have permission to add LumisPixel employees.")
    form = EmployeeCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            target, created_user = create_employee(actor_user=request.user, actor_employee=employee, **form.cleaned_data)
        except (EmployeeManagementError, PermissionError) as exc:
            messages.error(request, str(exc))
        else:
            try:
                send_employee_invitation(request, target, created_user=created_user)
            except EmployeeInvitationError as exc:
                messages.warning(request, str(exc))
            else:
                messages.success(request, f"{target.user.display_name} was added and the invitation was queued.")
            return redirect("internal_ops:employee_detail", employee_id=target.employee_id)
    context = _base_context(request)
    context["form"] = form
    return render(request, "internal_ops/employees/form.html", context)


@internal_employee_required
@require_http_methods(["GET", "POST"])
def employee_edit(request, employee_id):
    actor = actor_for_request(request)
    if not is_employee_manager(request.user, actor):
        return HttpResponseForbidden("You do not have permission to manage LumisPixel employees.")
    target = get_object_or_404(EmployeeProfile.objects.select_related("user", "department", "role", "manager__user"), employee_id=employee_id)
    if not can_manage_employee_target(request.user, target, actor):
        return HttpResponseForbidden("You do not have permission to manage this employee.")
    initial = {
        "first_name": target.user.first_name, "last_name": target.user.last_name, "title": target.title,
        "department": target.department_id, "role": target.role_id, "manager": target.manager_id,
        "status": target.status, "hire_date": target.hire_date,
    }
    form = EmployeeUpdateForm(request.POST or None, employee=target, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            target = update_employee(employee=target, actor_user=request.user, actor_employee=actor, **form.cleaned_data)
        except (EmployeeManagementError, PermissionError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Employee record updated and added to the audit trail.")
            return redirect("internal_ops:employee_detail", employee_id=target.employee_id)
    context = _base_context(request)
    context.update({"form": form, "target_employee": target, "editing": True})
    return render(request, "internal_ops/employees/form.html", context)


@internal_employee_required
@require_http_methods(["POST"])
def employee_resend_invitation(request, employee_id):
    actor = actor_for_request(request)
    if not is_employee_manager(request.user, actor):
        return HttpResponseForbidden("You do not have permission to manage LumisPixel employees.")
    target = get_object_or_404(EmployeeProfile.objects.select_related("user", "department", "role"), employee_id=employee_id)
    if not can_manage_employee_target(request.user, target, actor):
        return HttpResponseForbidden("You do not have permission to invite this employee.")
    try:
        delivery = send_employee_invitation(request, target, created_user=not target.user.has_usable_password())
    except EmployeeInvitationError as exc:
        messages.warning(request, str(exc))
    else:
        record_audit(
            actor=actor,
            category=InternalAuditEvent.Category.EMPLOYEE,
            action="employee.invitation.queued",
            target_type="employee_profile",
            target_id=target.employee_id,
            summary=f"Queued employee access email to {target.user.display_name}",
            reason="Employee access invitation requested again",
            metadata={"actor_user_id": str(request.user.pk), "superuser": request.user.is_superuser, "delivery_id": delivery.pk, "delivery_status": delivery.status},
        )
        messages.success(request, "Employee access email queued.")
    return redirect("internal_ops:employee_detail", employee_id=target.employee_id)

from django.contrib import messages
from django.db.models import Count, Q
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
from .models import Department, EmployeeProfile, InternalAuditEvent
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
def employee_list(request):
    scope = visible_employees(request.user)
    employees = scope.select_related("user", "department", "role", "manager__user", "manager__department", "manager__role")
    q = request.GET.get("q", "").strip()
    department = request.GET.get("department", "all")
    status = request.GET.get("status", "all")
    if q:
        employees = employees.filter(Q(employee_id__icontains=q) | Q(user__email__icontains=q) | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q) | Q(title__icontains=q))
    if department != "all":
        employees = employees.filter(department__code=department)
    if status != "all":
        employees = employees.filter(status=status)
    context = _base_context(request)
    totals = scope.aggregate(total_count=Count("pk"),
        active_count=Count("pk", filter=Q(status=EmployeeProfile.Status.ACTIVE)),
        invited_count=Count("pk", filter=Q(status=EmployeeProfile.Status.INVITED)),
        suspended_count=Count("pk", filter=Q(status=EmployeeProfile.Status.SUSPENDED)))
    if not context["can_manage_employees"]:
        totals["invited_count"] = totals["suspended_count"] = None
    rows, navigation = window(request, employees, ("pk",))
    for row in rows:
        row.show_private_access = can_view_employee_private(request.user, row, request.employee_profile)
        row.show_manager = directory_manager_visible(request.user, row.manager, request.employee_profile)
    context.update({
        "employees": rows, "navigation": navigation, "query": q, "selected_department": department, "selected_status": status,
        "departments": Department.objects.filter(is_active=True).annotate(employee_count=Count("employees", filter=Q(employees__in=scope))).order_by("name"),
        "status_choices": EmployeeProfile.Status.choices,
        **totals,
    })
    return render(request, "internal_ops/employees/list.html", context)


@internal_employee_required
def employee_detail(request, employee_id):
    target = get_object_or_404(visible_employees(request.user).select_related("user", "department", "role", "manager__user", "manager__department", "manager__role"), employee_id=employee_id)
    context = _base_context(request)
    audit_events = []
    if context["can_manage_employees"]:
        audit_events = project_events(summary_rows(visible_audit_events(request.user, InternalAuditEvent.objects.all()).filter(category=InternalAuditEvent.Category.EMPLOYEE, target_type="employee_profile", target_id=target.employee_id))[:30], include_metadata=False)
    context.update({
        "target_employee": target,
        "can_manage_target": can_manage_employee_target(request.user, target, request.employee_profile),
        "direct_reports": visible_employees(request.user).filter(manager=target).select_related("user", "department", "role").order_by("user__last_name", "user__first_name")[:50],
        "show_private_access": can_view_employee_private(request.user, target, request.employee_profile),
        "show_manager": directory_manager_visible(request.user, target.manager, request.employee_profile),
        "target_has_internal_access": eligible_employee(target) or (target.user.is_superuser and target.user.is_active),
        "audit_events": audit_events,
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

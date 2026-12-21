"""Organization administration and scope-safe, branch-by-branch reporting navigation."""
from django.contrib import messages
from django.db import IntegrityError
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .access import Capability, assignment_capabilities
from .decorators import internal_capability_required, internal_employee_required
from .employee_services import EmployeeManagementError, can_manage_employee_target
from .employee_views import _base_context
from .models import Department, EmployeeProfile, InternalRole
from .organization_forms import DepartmentForm, ReportingForm, RoleForm
from .organization_services import (SYSTEM_DEPARTMENTS, can_edit_department, can_edit_role,
                                    change_reporting_manager, save_department, save_role)
from .pagination import window
from .record_permissions import directory_eligibility, visible_employees


def _context(request, tab, **kwargs):
    return {**_base_context(request), "people_tab": tab, **kwargs}


def _counts(queryset):
    return queryset.annotate(employee_count=Count("employees"),
        active_count=Count("employees", filter=Q(employees__status=EmployeeProfile.Status.ACTIVE)))


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "HEAD"])
def department_list(request):
    q = request.GET.get("q", "").strip()[:120]
    status = request.GET.get("status", "all")
    rows = Department.objects.select_related("leader__user")
    if q:
        rows = rows.filter(Q(name__icontains=q) | Q(code__icontains=q))
    if status in ("active", "inactive"):
        rows = rows.filter(is_active=status == "active")
    rows, navigation = window(request, _counts(rows), ("name", "pk"))
    # Presentation only; unknown/custom departments keep a neutral building icon.
    icons = {"human-resources": "bi-people", "customer-support": "bi-headset",
             "engineering": "bi-code-slash", "ai-operations": "bi-cpu",
             "finance": "bi-cash-stack", "sales": "bi-graph-up-arrow",
             "marketing": "bi-megaphone", "photography-operations": "bi-camera",
             "trust-safety": "bi-shield-check", "executive": "bi-briefcase"}
    for row in rows:
        row.display_icon = icons.get(row.code, "bi-building")
    return render(request, "internal_ops/employees/departments.html", _context(
        request, "departments", departments=rows, navigation=navigation, query=q, selected_status=status))


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "HEAD"])
def department_detail(request, pk):
    department = get_object_or_404(_counts(Department.objects.select_related("leader__user")), pk=pk)
    roles, navigation = window(request, _counts(department.roles.all()), ("name", "pk"))
    return render(request, "internal_ops/employees/department_detail.html", _context(
        request, "departments", department=department, roles=roles, navigation=navigation,
        eligible_count=department.employees.filter(directory_eligibility()).count(),
        protected=department.code in SYSTEM_DEPARTMENTS,
        can_edit=can_edit_department(request.user, request.employee_profile, department)))


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "POST"])
def department_edit(request, pk=None):
    obj = get_object_or_404(Department, pk=pk) if pk is not None else None
    if obj is not None and not can_edit_department(request.user, request.employee_profile, obj):
        return HttpResponseForbidden("Protected department.")
    form = DepartmentForm(request.POST if request.method == "POST" else None, obj=obj)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        leader = data.get("leader")
        try:
            obj = save_department(actor_user=request.user, actor_employee=request.employee_profile,
                department_id=pk, name=data["name"], description=data["description"],
                is_active=data["is_active"], reason=data["reason"], version=data["version"],
                code=data.get("code"), leader_id=leader.pk if leader else None)
        except PermissionError:
            return HttpResponseForbidden("Department operation denied.")
        except EmployeeManagementError as exc:
            form.add_error(None, str(exc))
        except IntegrityError:
            form.add_error(None, "Conflicting organization record. Reload and try again.")
        else:
            messages.success(request, "Department saved.")
            return redirect("internal_ops:department_detail", pk=obj.pk)
    return render(request, "internal_ops/employees/organization_form.html", _context(
        request, "departments", form=form, obj=obj, heading="Edit department" if obj else "Create department",
        back_url="internal_ops:department_list", notice="System department identifiers and status are protected."))


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "HEAD"])
def role_list(request):
    q = request.GET.get("q", "").strip()[:120]
    status = request.GET.get("status", "all")
    department = request.GET.get("department", "all")[:60]
    rows = InternalRole.objects.select_related("department")
    if q:
        rows = rows.filter(Q(name__icontains=q) | Q(code__icontains=q))
    if status in ("active", "inactive"):
        rows = rows.filter(is_active=status == "active")
    if department == ":company":
        rows = rows.filter(department__isnull=True)
    elif department != "all":
        rows = rows.filter(department__code=department)
    rows, navigation = window(request, _counts(rows), ("name", "pk"))
    return render(request, "internal_ops/employees/roles.html", _context(
        request, "roles", roles=rows, navigation=navigation, query=q, selected_status=status,
        departments=Department.objects.order_by("name"), selected_department=department))


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "HEAD"])
def role_detail(request, pk):
    role = get_object_or_404(_counts(InternalRole.objects.select_related("department")), pk=pk)
    departments = Department.objects.filter(pk=role.department_id) if role.department_id else Department.objects.filter(is_active=True)
    departments, navigation = window(request, departments, ("name", "pk"))
    previews = [{"department": d, "grants": sorted(cap.value for cap in assignment_capabilities(d, role))}
                for d in departments]
    return render(request, "internal_ops/employees/role_detail.html", _context(
        request, "roles", role=role, previews=previews, navigation=navigation,
        can_edit=can_edit_role(request.user, request.employee_profile, role)))


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "POST"])
def role_edit(request, pk=None):
    obj = get_object_or_404(InternalRole.objects.select_related("department"), pk=pk) if pk is not None else None
    if obj is not None and not can_edit_role(request.user, request.employee_profile, obj):
        return HttpResponseForbidden("Protected role.")
    if request.method == "POST" and any(key in request.POST for key in ("is_executive", "permissions", "capabilities", "is_superuser", "is_staff")):
        return HttpResponseForbidden("Permission grants cannot be changed here.")
    form = RoleForm(request.POST if request.method == "POST" else None, obj=obj)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        department = data.get("department")
        try:
            obj = save_role(actor_user=request.user, actor_employee=request.employee_profile,
                role_id=pk, name=data["name"], description=data["description"],
                is_active=data["is_active"], reason=data["reason"], version=data["version"],
                code=data.get("code"), department_id=department.pk if department else None)
        except PermissionError:
            return HttpResponseForbidden("Role operation denied.")
        except EmployeeManagementError as exc:
            form.add_error(None, str(exc))
        except IntegrityError:
            form.add_error(None, "Conflicting organization record. Reload and try again.")
        else:
            messages.success(request, "Role saved.")
            return redirect("internal_ops:role_detail", pk=obj.pk)
    return render(request, "internal_ops/employees/organization_form.html", _context(
        request, "roles", form=form, obj=obj, heading="Edit role" if obj else "Create role",
        back_url="internal_ops:role_list", notice="Roles use existing policy grants. Executive roles are protected."))


@internal_employee_required
@require_http_methods(["GET", "HEAD"])
def organization_chart(request):
    scope = visible_employees(request.user)
    focus_id = request.GET.get("employee", "").strip()[:32]
    department = request.GET.get("department", "all")[:60]
    focus = parent = None
    if focus_id:
        focus = get_object_or_404(scope.select_related("user", "department", "role"), employee_id=focus_id)
        parent = scope.filter(pk=focus.manager_id).select_related("user", "department").first() if focus.manager_id else None
        rows = scope.filter(manager=focus)
    else:
        # A hidden parent must not leak via the root selection or parent label.
        rows = scope.filter(Q(manager__isnull=True) | ~Q(manager_id__in=scope.order_by().values("pk")))
        if department != "all":
            rows = rows.filter(department__code=department)
    total = rows.count()
    rows = rows.select_related("user", "department", "role").annotate(
        visible_children=Count("direct_reports", filter=Q(direct_reports__in=scope)))
    rows, navigation = window(request, rows, ("employee_id", "pk"))
    for row in rows:
        row.can_change_manager = can_manage_employee_target(request.user, row, request.employee_profile)
    departments = Department.objects.filter(pk__in=scope.order_by().values("department_id")).order_by("name")
    return render(request, "internal_ops/employees/organization.html", _context(
        request, "organization", focus=focus, parent=parent, employees=rows, navigation=navigation,
        total=total, selected_department=department, departments=departments,
        can_change_focus=bool(focus and can_manage_employee_target(request.user, focus, request.employee_profile))))


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "POST"])
def employee_manager_edit(request, employee_id):
    target = get_object_or_404(visible_employees(request.user).select_related("user", "role", "department"), employee_id=employee_id)
    if not can_manage_employee_target(request.user, target, request.employee_profile):
        return HttpResponseForbidden("Reporting change denied.")
    form = ReportingForm(request.POST if request.method == "POST" else None, employee=target)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            change_reporting_manager(actor_user=request.user, actor_employee=request.employee_profile,
                employee_id=target.pk, manager_id=data["manager"].pk if data["manager"] else None,
                reason=data["reason"], version=data["version"])
        except PermissionError:
            return HttpResponseForbidden("Reporting change denied.")
        except EmployeeManagementError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Reporting relationship saved.")
            return redirect("internal_ops:employee_detail", employee_id=target.employee_id)
    return render(request, "internal_ops/employees/organization_form.html", _context(
        request, "organization", form=form, obj=None, heading="Change manager", back_url="internal_ops:organization_chart",
        notice="Changing the reporting line does not change the employee's role or permissions."))

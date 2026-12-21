from django import forms
from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .access import Capability, eligible_employee
from .approval_permissions import visible_approvals
from .audit_permissions import visible_audit_events, project_events, summary_rows
from .decorators import internal_employee_required, internal_capability_required
from .employee_lifecycle import (acknowledge_onboarding, execute_employee_access,
    request_employee_access, withdraw_employee_access, dedicated_requests, TRANSITIONS)
from .employee_services import can_manage_employee_target, EmployeeManagementError
from .employee_overview import invitation_summaries
from .employee_views import _base_context
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole
from .pagination import window
from .record_permissions import visible_employees, can_view_employee_private
from .support_permissions import visible_tickets


class AccessRequestForm(forms.Form):
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    status = forms.ChoiceField()
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False)
    role = forms.ModelChoiceField(queryset=InternalRole.objects.none(), required=False)
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, target, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [(value, label) for value, label in EmployeeProfile.Status.choices
            if value == target.status or value in TRANSITIONS.get(target.status, set())]
        self.fields["department"].queryset = Department.objects.filter(Q(is_active=True) | Q(pk=target.department_id))
        self.fields["role"].queryset = InternalRole.objects.filter(Q(is_active=True) | Q(pk=target.role_id)).select_related("department")
        self.initial.update(revision=target.access_revision, status=target.status,
                            department=target.department_id, role=target.role_id)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.HiddenInput):
                field.widget.attrs["class"] = "emp-field"


@internal_employee_required
@require_GET
def employee_onboarding(request):
    context = _base_context(request)
    scope = visible_employees(request.user)
    own = request.employee_profile
    context.update(people_tab="onboarding", own=own)
    if context["can_manage_employees"]:
        active = scope.filter(status=EmployeeProfile.Status.ACTIVE)
        totals = active.aggregate(active=Count("pk"),
            acknowledged=Count("pk", filter=Q(onboarding_acknowledged_at__isnull=False)),
            setup=Count("pk", filter=Q(password_setup_completed_at__isnull=False)))
        state = request.GET.get("state", "all")
        rows = scope
        if state == "unacknowledged":
            rows = active.filter(onboarding_acknowledged_at__isnull=True)
        elif state == "acknowledged":
            rows = active.filter(onboarding_acknowledged_at__isnull=False)
        elif state == "invited":
            rows = scope.filter(status="invited")
        rows, navigation = window(request, rows.select_related("user", "department", "role"), ("-created_at", "-pk"))
        evidence = invitation_summaries(rows)
        for row in rows:
            row.invitation = evidence.get(row.pk)
            row.can_invite = can_manage_employee_target(request.user, row, own) and eligible_employee(row)
        context.update(rows=rows, navigation=navigation, totals=totals, selected_state=state)
    return render(request, "internal_ops/employees/onboarding.html", context)


@internal_employee_required
@require_POST
def employee_acknowledge(request):
    if request.POST.get("confirm") != "acknowledge":
        return HttpResponseBadRequest("Explicit acknowledgement required.")
    try:
        acknowledge_onboarding(request.user)
    except PermissionError:
        return HttpResponseForbidden("Onboarding acknowledgement unavailable.")
    messages.success(request, "Your onboarding acknowledgement was recorded.")
    return redirect("internal_ops:employee_onboarding")


@internal_employee_required
@require_GET
def employee_activity(request, employee_id):
    scope = visible_employees(request.user)
    target = get_object_or_404(scope.select_related("user", "department"), employee_id=employee_id)
    if not can_view_employee_private(request.user, target, request.employee_profile):
        return HttpResponseForbidden("Employee activity access is required.")
    events = visible_audit_events(request.user, InternalAuditEvent.objects.all()).filter(actor=target)
    events, navigation = window(request, summary_rows(events), ("-created_at", "-pk"))
    tickets = visible_tickets(request.user).filter(assignee=target)
    open_tickets = tickets.exclude(status__in=("resolved", "closed"))
    return render(request, "internal_ops/employees/activity.html", {**_base_context(request),
        "target": target, "events": project_events(events, include_metadata=False), "navigation": navigation,
        "ticket_count": tickets.count(), "open_ticket_count": open_tickets.count(),
        "tickets": list(open_tickets.order_by("-updated_at", "-pk").values("reference", "status", "updated_at")[:10]),
        "report_count": scope.filter(manager=target).count(),
        "led_departments": Department.objects.filter(leader=target).order_by("name"),
        "approval_count": visible_approvals(request.user).filter(requester=target, status__in=("pending", "approved")).count()})


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_http_methods(["GET", "POST"])
def employee_access_request(request, employee_id):
    target = get_object_or_404(visible_employees(request.user).select_related("user", "department", "role"),
                               employee_id=employee_id)
    if target.user.is_staff or target.user.is_superuser or not can_manage_employee_target(request.user, target, request.employee_profile):
        return HttpResponseForbidden("Employee access request denied.")
    form = AccessRequestForm(request.POST if request.method == "POST" else None, target=target)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            approval = request_employee_access(request.user, target.employee_id, expected_revision=data["revision"],
                status=data["status"], department_id=data["department"].pk if data["department"] else None,
                role_id=data["role"].pk if data["role"] else None, reason=data["reason"])
        except PermissionError:
            return HttpResponseForbidden("Employee access request denied.")
        except EmployeeManagementError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Employee access request submitted for independent Executive review.")
            return redirect("internal_ops:approval_detail", reference=approval.reference)
    pending = visible_approvals(request.user).filter(pk__in=dedicated_requests().order_by().values("pk"),
        target_id=target.employee_id, status__in=("pending", "approved")).first()
    return render(request, "internal_ops/employees/access_request.html", {**_base_context(request),
        "target": target, "form": form, "pending": pending})


@internal_capability_required(Capability.EMPLOYEE_ASSIGN_EXECUTIVE)
@require_POST
def employee_access_execute(request, reference):
    approval = get_object_or_404(visible_approvals(request.user), reference=reference)
    if request.POST.get("confirm") != "execute":
        return HttpResponseBadRequest("Explicit execution confirmation required.")
    try:
        execute_employee_access(request.user, approval.pk, note=request.POST.get("note", ""))
    except PermissionError:
        return HttpResponseForbidden("Employee access execution denied.")
    except EmployeeManagementError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Approved employee access change executed.")
    return redirect("internal_ops:approval_detail", reference=reference)


@internal_capability_required(Capability.EMPLOYEE_MANAGE)
@require_POST
def employee_access_withdraw(request, reference):
    approval = get_object_or_404(visible_approvals(request.user), reference=reference)
    try:
        withdraw_employee_access(request.user, approval.pk, note=request.POST.get("note", ""))
    except PermissionError:
        return HttpResponseForbidden("Employee request withdrawal denied.")
    except EmployeeManagementError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Employee request withdrawn.")
    return redirect("internal_ops:approval_detail", reference=reference)

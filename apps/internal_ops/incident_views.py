"""Authorized incident response and maintenance presentation."""
from datetime import timedelta
from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .access import Capability, can_view_system_key, eligible_employee, has_capability
from .decorators import internal_capability_required
from .incident_engine import transition, create_maintenance, cancel_maintenance
from .incident_permissions import visible_incidents, visible_maintenance
from .incident_policies import POLICIES
from .models import EmployeeProfile
from .monitoring_contracts import registry
from .pagination import window
from .system_presentation import workspace


def label_rows(rows):
    contracts = {c.key: c for c in registry()}
    for item in rows:
        item.dependency_label = contracts[item.dependency].label if item.dependency in contracts else "Infrastructure condition"
        item.status_label = item.status.replace("_", " ").capitalize()
    return rows


@internal_capability_required(Capability.SYSTEM_INCIDENT_READ)
@require_http_methods(["GET"])
def incidents(request):
    actor = request.employee_profile
    qs = visible_incidents(request.user, actor)
    from django.db.models import Count, Q
    totals = qs.aggregate(active=Count("pk",filter=~Q(status__in=("resolved","closed"))),
        critical=Count("pk",filter=Q(severity="sev1") & ~Q(status__in=("resolved","closed"))),
        unassigned=Count("pk",filter=Q(assignee__isnull=True) & ~Q(status__in=("resolved","closed"))))
    status = request.GET.get("status","all")
    severity = request.GET.get("severity","all")
    from django.http import Http404
    if status not in ("all","active","resolved","closed") or severity not in ("all","sev1","sev2","sev3","sev4"):
        raise Http404("Unknown incident filter")
    if status == "active":
        qs = qs.exclude(status__in=("resolved","closed"))
    elif status != "all":
        qs = qs.filter(status=status)
    if severity != "all":
        qs = qs.filter(severity=severity)
    rows, navigation = window(request, qs.select_related("assignee"), ("-detected_at", "-pk"))
    return render(request, "internal_ops/system/incidents.html", {**workspace(request.user,actor,"alerts"),
        "incidents": label_rows(rows), "navigation": navigation, "totals":totals,"status_filter":status,"severity_filter":severity})


@internal_capability_required(Capability.SYSTEM_INCIDENT_READ)
@require_http_methods(["GET", "POST"])
def incident_detail(request, pk):
    actor = request.employee_profile
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            assignee_id = int(request.POST["assignee"]) if action == "assign" else None
            transition(request.user, actor, pk, action, assignee_id)
            messages.success(request, "Incident updated.")
        except (ValueError, KeyError, OverflowError):
            messages.error(request, "Invalid incident operation or insufficient recovery evidence.")
        return redirect("internal_ops:system_incident_detail", pk=pk)
    rows = visible_incidents(request.user, actor)
    incident = label_rows([get_object_or_404(rows.select_related("assignee"), pk=pk)])[0]
    contracts = {c.key: c for c in registry()}
    contract = contracts.get(incident.dependency)
    capabilities = set(contract.capabilities) if contract else set()
    # Correlation is a bounded suggestion, never a root-cause assertion or an automatic merge.
    keys = [c.key for c in contracts.values() if c.key != incident.dependency and capabilities.intersection(c.capabilities)]
    related = label_rows(list(rows.filter(dependency__in=keys,
        detected_at__range=(incident.detected_at-timedelta(minutes=10), incident.detected_at+timedelta(minutes=10)))
        .order_by("-detected_at", "-pk")[:5]))
    can_manage = has_capability(request.user, Capability.SYSTEM_INCIDENT_MANAGE, actor)
    can_assign = can_manage and has_capability(request.user, Capability.SYSTEM_INCIDENT_ASSIGN, actor) and incident.status != "closed"
    can_resolve = can_manage and has_capability(request.user, Capability.SYSTEM_INCIDENT_RESOLVE, actor)
    actions = {"detected": ["acknowledge"], "acknowledged": ["investigate"], "investigating": ["mitigate"],
        "mitigating": ["investigate"], "recovery_verification": ["resolve"] if can_resolve else [],
        "resolved": ["close"] if can_resolve else []}.get(incident.status, []) if can_manage else []
    assignees = []
    if can_assign:
        candidates = EmployeeProfile.objects.filter(status="active", department__code__in=["engineering", "executive"],
            user__is_active=True).select_related("user", "department", "role").order_by("pk")[:100]
        assignees = [{"id": p.pk, "label": p.employee_id} for p in candidates
            if eligible_employee(p) and can_view_system_key(p.user, incident.dependency, p)]
    events, navigation = window(request, incident.events.all(), ("-created_at", "-pk"))
    return render(request, "internal_ops/system/incident_detail.html", {**workspace(request.user,actor,"alerts"), "incident":incident,
        "events": events, "navigation": navigation, "related": related, "impact": sorted(capabilities),
        "actions": actions, "assignees": assignees, "notices": incident.notices.order_by("-pk")[:10]})


class MaintenanceForm(forms.Form):
    dependency = forms.ChoiceField()
    start = forms.DateTimeField(help_text="Include an explicit time zone offset.")
    end = forms.DateTimeField(help_text="Include an explicit time zone offset.")
    reason = forms.ChoiceField(choices=[("planned_change","Planned change"),("provider_maintenance","Provider maintenance"),("investigation","Investigation")])

    def __init__(self, choices, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["dependency"].choices = choices


@internal_capability_required(Capability.SYSTEM_INCIDENT_READ)
@require_http_methods(["GET", "POST"])
def maintenance(request):
    actor = request.employee_profile
    can_manage = has_capability(request.user, Capability.SYSTEM_MAINTENANCE_MANAGE, actor)
    choices = [(c.key,c.label) for c in registry() if c.key in POLICIES and can_view_system_key(request.user,c.key,actor)]
    form = MaintenanceForm(choices, request.POST if request.method == "POST" else None)
    if request.method == "POST":
        from django.core.exceptions import PermissionDenied
        if not can_manage:
            raise PermissionDenied("Maintenance management access required.")
        try:
            if request.POST.get("action") == "cancel":
                pk = int(request.POST["window_id"])
                if not 0 < pk <= 2**63-1:
                    raise ValueError("Invalid maintenance identifier.")
                cancel_maintenance(request.user,actor,pk)
            elif request.POST.get("action") == "create" and form.is_valid():
                data = form.cleaned_data
                create_maintenance(request.user,actor,data["dependency"],data["start"],data["end"],data["reason"])
            else:
                raise ValueError("Invalid maintenance request.")
            messages.success(request,"Maintenance window updated.")
        except (ValueError, KeyError, OverflowError):
            messages.error(request,"Invalid, overlapping or expired maintenance request.")
        return redirect("internal_ops:system_maintenance")
    rows, navigation = window(request, visible_maintenance(request.user,actor), ("-starts_at","-pk"))
    labels = dict(choices)
    for row in rows:
        row.dependency_label = labels.get(row.dependency,"Infrastructure condition")
        row.can_cancel = can_manage and row.cancelled_at is None and row.ends_at > timezone.now()
    return render(request,"internal_ops/system/maintenance.html", {**workspace(request.user,actor,"alerts"),"windows":rows,"navigation":navigation,"form":form,"can_manage":can_manage})

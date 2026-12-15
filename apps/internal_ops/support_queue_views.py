"""Read-only scoped queue hub and explicitly approved SLA configuration."""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods
from django.views.decorators.cache import never_cache
from django.utils import timezone

from .decorators import internal_employee_required
from .employee_services import EmployeeManagementError
from .intelligence_contracts import fresh_actor
from .models import SupportSLAPolicy, SupportTicket
from .support_operations import directory_url
from .support_permissions import visible_tickets, manages_support
from .support_sla import configure_policy,deactivate_policy,summary


def shell(actor,tab):
    return dict(employee=getattr(actor,"employee_profile",None),is_internal_superuser=actor.is_superuser,
                active_nav="tickets",support_tab=tab,can_manage_library=manages_support(actor))


@internal_employee_required
@never_cache
@require_GET
def queues(request):
    actor = fresh_actor(request.user)
    scope = visible_tickets(actor).order_by()
    active = scope.exclude(status__in=("resolved","closed"))
    profile = getattr(actor,"employee_profile",None)
    active_q=~Q(status__in=("resolved","closed"))
    entries=[]
    def add(label,predicate,**filters):
        entries.append((label,predicate,filters))
    if profile:
        add("My active tickets",active_q & Q(assignee=profile),mine=1,active=1)
        if profile.department_id:
            add("My department",active_q & Q(queue_id=profile.department_id),department=profile.department.code,active=1)
    add("Unassigned",active_q & Q(assignee__isnull=True),unassigned=1)
    add("New / open",Q(status="open"),status="open")
    add("Awaiting staff action",Q(status__in=("open","in_progress")),status="staff_action")
    add("Awaiting customer",Q(status="waiting_customer"),status="waiting_customer")
    add("Urgent & high",active_q & Q(priority__in=("urgent","high")),priority="high_urgent",active=1)
    add("Overdue",active_q & Q(due_at__lt=timezone.now()),overdue=1)
    add("Escalated",active_q & Q(escalated_at__isnull=False),escalated=1,active=1)
    add("Resolved",Q(status="resolved"),status="resolved")
    counts=scope.aggregate(**{f"n{i}":Count("pk",filter=predicate) for i,(_,predicate,_) in enumerate(entries)})
    cards=[dict(label=label,total=counts[f"n{i}"],url=directory_url(**filters)) for i,(label,_,filters) in enumerate(entries)]
    department_rows = active.values("queue__code","queue__name").annotate(total=Count("pk"),unassigned=Count("pk",filter=Q(assignee__isnull=True))).order_by("-total","queue__code")[:50]
    departments=[dict(label=row["queue__name"] or "No department",total=row["total"],unassigned=row["unassigned"],
        url=directory_url(department=row["queue__code"] or "unassigned",active=1)) for row in department_rows]
    return render(request,"internal_ops/tickets/queues.html",{**shell(actor,"queues"),"cards":cards,"departments":departments,"sla":summary(scope,timezone.now())})


class PolicyForm(forms.Form):
    priority = forms.ChoiceField(choices=SupportTicket.Priority.choices)
    response_minutes = forms.IntegerField(min_value=2,max_value=525600)
    resolution_minutes = forms.IntegerField(min_value=2,max_value=525600)
    warning_minutes = forms.IntegerField(min_value=1,max_value=525599)
    reopening = forms.ChoiceField(choices=(("","Choose a rule"),("restart","Restart resolution clock"),("retain","Retain original resolution deadline")))
    reason = forms.CharField(max_length=500,widget=forms.Textarea(attrs={"rows":3}))
    confirmed = forms.BooleanField(label="I confirm these targets and elapsed-time rules have been approved")


@internal_employee_required
@never_cache
@require_http_methods(["GET","POST"])
def sla_policies(request):
    actor = fresh_actor(request.user)
    if not actor.is_superuser:
        raise PermissionDenied
    form = PolicyForm()
    if request.method == "POST":
        if request.POST.get("action") == "deactivate":
            try:
                deactivate_policy(actor,request.POST.get("priority",""),request.POST.get("reason",""),request.POST.get("version",""))
            except (ValidationError,EmployeeManagementError) as exc:
                messages.error(request,str(exc))
            else:
                messages.success(request,"Policy deactivated for new tickets. Existing clocks are retained.")
            return redirect("internal_ops:support_sla_policies")
        form = PolicyForm(request.POST)
        if form.is_valid():
            data=form.cleaned_data.copy()
            data["restart_on_reopen"]=data.pop("reopening")=="restart"
            try:
                configure_policy(actor,**data)
            except (ValidationError,EmployeeManagementError) as exc:
                form.add_error(None,str(exc))
            else:
                messages.success(request,"Approved policy activated for new tickets.")
                return redirect("internal_ops:support_sla_policies")
    policies=SupportSLAPolicy.objects.filter(is_active=True).order_by("priority")
    return render(request,"internal_ops/tickets/sla_policies.html",{**shell(actor,"sla"),"form":form,"policies":policies})

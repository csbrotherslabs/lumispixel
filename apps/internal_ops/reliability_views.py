from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET
from .access import Capability, can_view_system_key
from .decorators import internal_capability_required
from .monitoring_contracts import registry
from .reliability_history import history_points, PUBLIC, INCIDENTS
from .monitoring_engine import latest_checks
from .system_presentation import workspace, decorate_checks, CAPACITY, history_charts


@internal_capability_required(Capability.SYSTEM_INCIDENT_READ)
@require_GET
def reliability(request):
    actor = request.employee_profile
    choices = [(c.key,c.label) for c in registry() if can_view_system_key(request.user,c.key,actor)]
    if can_view_system_key(request.user,INCIDENTS,actor):
        choices.append((INCIDENTS,"Incident response"))
    key = request.GET.get("dependency", PUBLIC)
    days = request.GET.get("days","30")
    if days not in ("7","30","90") or key not in dict(choices):
        raise Http404("History not found")
    points = history_points(request.user,actor,key,int(days))
    labels = {"samples":"Sampled minutes","observed_availability":"Observed availability (%)",
        "definitive_minutes":"Definitive minutes","coverage_percent":"Coverage (%)",
        "mean_latency_ms":"Mean latency (ms)","max_latency_ms":"Maximum latency (ms)",
        "mean_capacity_percent":"Mean capacity (%)","max_capacity_percent":"Peak capacity (%)",
        "rx_mean_bytes_per_second":"Mean received bytes/s","tx_mean_bytes_per_second":"Mean transmitted bytes/s",
        "rx_max_bytes_per_second":"Peak received bytes/s","tx_max_bytes_per_second":"Peak transmitted bytes/s",
        "incident_count":"Detected incidents","recurrences":"Recurring incidents","relapses":"Relapses",
        "recovered":"Verified recoveries","resolved":"Resolved incidents","mttd_seconds":"Mean detection (s)",
        "mtta_seconds":"Mean acknowledgement (s)","mttr_seconds":"Mean verified recovery (s)"}
    for point in points:
        point["metrics"] = [(labels[k],v) for k,v in point["values"].items() if k in labels]
    return render(request,"internal_ops/system/reliability.html",{**workspace(request.user,actor,"reliability"),"capacity_checks":[c for c in decorate_checks(latest_checks(request.user,actor)) if c["key"] in CAPACITY],
        "charts":history_charts(points,labels),"choices":choices,"selected":key,
        "selected_label":dict(choices)[key],"days":days,"points":points})

"""Scoped presentation over existing persisted evidence; no new collectors."""
from django.urls import reverse
from .access import Capability, has_capability
from .reliability_history import capacity_bp

WORKERS = {"platform.celery_broker","platform.worker_responses","platform.queue_backlog","platform.queue_age",
           "platform.scheduler","platform.beat_process","platform.monitor_runs","platform.ai_processing","automation.reconciliation"}
CAPACITY = {"platform.host_cpu","platform.host_memory","platform.host_disk","platform.host_network",
            "platform.database_pool","platform.redis_memory"}
GROUPS = (
    ("Application & database","hdd-network",{"platform.application_http","platform.public_live","platform.public_ready",
        "platform.database","platform.database_activity","platform.database_pool","platform.application_errors"}),
    ("Processing & scheduler","cpu",WORKERS),
    ("Storage & communications","cloud",{"platform.gallery_storage","platform.cdn_delivery","platform.email_delivery","platform.email_reconciliation"}),
    ("Host & resource capacity","speedometer2",CAPACITY-{"platform.database_pool"}),
)


def workspace(user,actor,section):
    root = reverse("internal_ops:system")
    platform = has_capability(user,Capability.SYSTEM_INCIDENT_READ,actor)
    links = [("overview","Overview",root)]
    if platform:
        links += [("infrastructure","Infrastructure",root+"?section=infrastructure"),
                  ("workers","Workers & Scheduler",root+"?section=workers")]
    links += [("alerts","Alerts & Incidents",reverse("internal_ops:system_incidents") if platform else root+"?section=alerts")]
    if platform:
        links += [("reliability","Capacity & Reliability",reverse("internal_ops:system_reliability")),
                  ("evidence","Data Evidence",root+"?section=evidence")]
    return {"system_section":section,"system_navigation":[{"key":k,"label":l,"url":u} for k,l,u in links],
            "platform_access":platform,"can_run_checks":has_capability(user,Capability.SYSTEM_RUN_CHECKS,actor)}


def decorate_checks(checks):
    for c in checks:
        c["display_id"] = c["key"].replace(".","-").replace("_","-")
        bp = capacity_bp(c["key"], c["metric_values"])
        c["capacity_percent"] = bp/100 if bp is not None else None
        c["capacity_bar"] = min(100,bp/100) if bp is not None else None
    return format_measurements(checks)


def evidence_groups(checks):
    return [{"title":label,"icon":icon,"cards":[c for c in checks if c["key"] in keys]}
        for label,icon,keys in GROUPS if any(c["key"] in keys for c in checks)]


def overview_metrics(checks, totals):
    critical = [c for c in checks if c["critical"]]
    known = [c for c in critical if c["status"] in ("healthy","unhealthy","degraded")]
    return [{"label":"Critical dependencies healthy","value":sum(c["status"]=="healthy" for c in known) if known else None,
             "note":f"{len(known)} of {len(critical)} critical signals verified","icon":"heart-pulse"},
            {"label":"Unresolved alerts","value":totals["open_count"],"note":"Open and acknowledged","icon":"bell"},
            {"label":"Critical alerts","value":totals["critical_count"],"note":"Require operational review","icon":"exclamation-circle"},
            {"label":"Unverified critical signals","value":len(critical)-len(known),"note":"Missing, disabled or stale","icon":"activity"}] if critical else [
            {"label":"Unresolved alerts","value":totals["open_count"],"note":"Open and acknowledged","icon":"bell"},
            {"label":"Critical alerts","value":totals["critical_count"],"note":"Require review","icon":"exclamation-circle"},
            {"label":"Warnings","value":totals["warning_count"],"note":"Operational attention","icon":"exclamation-triangle"}]


def history_charts(points, labels):
    """Small accessible chart series, preserving gaps; no synthetic zero."""
    from decimal import Decimal
    preferred = ("observed_availability","coverage_percent","mean_capacity_percent","max_capacity_percent",
        "mean_latency_ms","max_latency_ms","rx_mean_bytes_per_second","tx_mean_bytes_per_second",
        "incident_count","mttd_seconds","mtta_seconds","mttr_seconds")
    charts=[]
    for key in preferred:
        values=[p["values"].get(key) for p in points]
        known=[Decimal(v) for v in values if v is not None]
        if not known:
            continue
        maximum=max(known)
        scale=max(Decimal(100),maximum) if key in ("observed_availability","coverage_percent","mean_capacity_percent","max_capacity_percent") else max(Decimal(1),maximum)
        coords=[]
        segments=[]
        segment=[]
        for i,v in enumerate(values):
            if v is None:
                if segment:
                    segments.append(" ".join(segment))
                    segment=[]
                continue
            x=round(28+544*i/max(1,len(values)-1),2)
            y=round(126-112*float(Decimal(v)/scale),2)
            coords.append({"x":x,"y":y,"day":points[i]["day"],"value":v})
            segment.append(f"{x},{y}")
        if segment:
            segments.append(" ".join(segment))
        charts.append({"label":labels[key],"segments":segments,"coords":coords,"scale":scale,
            "known":len(known),"expected":len(points),"latest":values[-1],"first_day":points[0]["day"],"last_day":points[-1]["day"]})
    return charts[:4]


def worker_summary(checks):
    by_key={c["key"]:c for c in checks}
    worker=by_key.get("platform.worker_responses",{})
    queue=by_key.get("platform.queue_backlog",{})
    scheduler=by_key.get("platform.scheduler",{})
    ready=queue.get("metric_values",{})
    count=worker.get("metric_values",{}).get("responding_workers")
    return [
        {"label":"Responding workers","value":count,"note":"Observed replies, not fleet inventory","icon":"hdd-network"},
        {"label":"Ready messages","value":sum(ready.values()) if ready else None,"note":"Configured broker queues only","icon":"layers"},
        {"label":"Dispatcher heartbeat","value":scheduler.get("status_label","Unavailable"),"note":"Task execution, not Beat process health","icon":"clock"},
    ]


def format_measurements(checks):
    """Keep exact numeric evidence in the drawer; simplify read-only capacity displays."""
    for c in checks:
        for m in c["metrics"]:
            label,value=m["label"],m["value"]
            if "(bytes)" in label:
                for suffix,scale in (("TiB",1024**4),("GiB",1024**3),("MiB",1024**2),("KiB",1024)):
                    if value>=scale:
                        m["display"]=f"{value/scale:,.2f} {suffix}"
                        break
                else:
                    m["display"]=f"{value:,} B"
            elif "bytes/s" in label:
                m["display"]=f"{value/1024**2:,.2f} MiB/s" if value>=1024**2 else f"{value:,} B/s"
            elif "basis points" in label:
                m["display"]=f"{value/100:,.1f}%"
            else:
                m["display"]=f"{value:,}"
    return checks

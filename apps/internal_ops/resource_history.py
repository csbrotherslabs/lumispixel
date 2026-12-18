"""IW10 history reuses IW5 capture and exact daily snapshots, never backfills stocks."""
from datetime import timedelta
from decimal import Decimal
from django.db.models import Count, Q, Sum, Max
from django.http import Http404
from django.utils import timezone
from apps.ai_engine.models import ProcessingAttempt
from .ai_processing import job_source, PIPELINES
from .intelligence_contracts import Reading, Period
from .intelligence_history import days, load_financial_history
from .intelligence_snapshots import _current_day
from .models import InfrastructureCostRecord
from .storage_intelligence import format_bytes, platform_capacity_counts
from .infrastructure_intelligence import money

STORAGE_KEYS=("resource.billed_bytes","resource.reserved_bytes","resource.committed_bytes","storage.logical_bytes")
AI_KEYS=("resource.attempt_starts","resource.attempt_ends","resource.attempt_failures","ai.settled_units","ai.reversed_units")
RELATIONS={"gallery":"gallery_job","face":"face_job","semantic":"semantic_job"}


def attempts(workspace=None):
    predicate=Q(pk__in=[])
    for pipeline,_ in PIPELINES:
        qs,_,owner,_,_,_=job_source(pipeline)
        if workspace is not None:
            qs=qs.filter(**{owner:workspace})
        predicate |= Q(**{RELATIONS[pipeline]+"_id__in":qs.values("pk")})
    return ProcessingAttempt.objects.filter(predicate)


def attempt_counts(period,workspace=None):
    qs=attempts(workspace)
    started=Q(started_at__gte=period.start,started_at__lt=period.end)
    ended=Q(ended_at__gte=period.start,ended_at__lt=period.end)
    return qs.filter(started|ended).aggregate(starts=Count("pk",filter=started),
        ends=Count("pk",filter=ended),failures=Count("pk",filter=ended & Q(outcome="failed")))


def previous_month(now):
    return (now.date().replace(day=1)-timedelta(days=1)).replace(day=1)


def resource_readings(period,*,flow_only=False):
    data=attempt_counts(period)
    readings=[Reading("resource.attempt_"+key,value) for key,value in data.items()]
    if not flow_only:
        billed,reserved,_=platform_capacity_counts()
        readings += [Reading("resource.billed_bytes",billed),Reading("resource.reserved_bytes",reserved),
            Reading("resource.committed_bytes",billed+reserved)]
        pools=InfrastructureCostRecord.objects.filter(period=previous_month(timezone.now()),provenance="provider_reported").count()
        readings.append(Reading("resource.cost_pool_coverage",pools))
    else:
        # Capture validates the complete registry before dropping stock readings.
        readings += [Reading(k,None,status="unavailable") for k in (*STORAGE_KEYS[:3],"resource.cost_pool_coverage")]
    return readings


def history_context(request,domain):
    n=request.GET.get("days","30")
    if n not in ("7","30","90"):
        raise Http404("Unknown history window")
    today=_current_day(timezone.now()).start
    buckets=days(Period(today-timedelta(days=int(n)),today))
    keys=STORAGE_KEYS if domain=="storage" else AI_KEYS
    rows=load_financial_history(request.user,keys,buckets,"")
    series=[]
    from .intelligence_contracts import REGISTRY
    for key in keys:
        points=[]
        for bucket in buckets:
            row=rows.get((key,bucket.start,""),{})
            value=row.get("value")
            points.append({"day":bucket.start.date(),"value":value,"status":row.get("status","unavailable"),
                "display":format_bytes(value) if REGISTRY[key].unit=="bytes" else ("Unavailable" if value is None else f"{value:,.0f}"),
                "observed":row.get("calculated_at")})
        measured=[p for p in points if p["status"]=="measured" and p["value"] is not None]
        max_value=max((p["value"] for p in measured),default=0)
        for p in points:
            p["height"]=max(2,int(p["value"]*100/max_value)) if p["status"]=="measured" and p["value"] and max_value else 0
        first,last=points[0],points[-1]
        change=None
        if REGISTRY[key].kind=="stock" and first["status"]==last["status"]=="measured":
            change=format_bytes(last["value"]-first["value"])
        series.append({"label":REGISTRY[key].label,"points":points,"coverage":len(measured),"expected":len(points),
            "kind":REGISTRY[key].kind,"change":change})
    # Deterministic review signal, not ML or a forecast. Compare yesterday with
    # the preceding seven fully observed daily counts; no incomplete baseline.
    anomaly=None
    if domain=="ai":
        p=series[0]["points"]
        if len(p)>=8 and all(x["status"]=="measured" for x in p[-8:]):
            baseline=sum(x["value"] for x in p[-8:-1])/Decimal(7)
            anomaly={"baseline":baseline,"latest":p[-1]["value"],
                "review":p[-1]["value"]>=max(Decimal(10),baseline*2)}
    return {"history_days":n,"history_series":series,"history_anomaly":anomaly}


def monthly_cost_evidence(queryset, months):
    """Trusted bounded monthly cost grouping; caller scopes currency and authority."""
    months = tuple(months)
    if len(months) > 12:
        raise ValueError("Cost history month budget exceeded.")
    return {(row["period"], row["provenance"]): row for row in queryset.filter(
                period__in=months).order_by().values("period", "provenance").annotate(
                    total=Sum("amount"), count=Count("pk"), latest_import=Max("created_at"))}


def cost_history(request):
    from .infrastructure_intelligence import scope
    filters,ctx=scope(request)
    selected=filters.pop("period")
    currency=filters.setdefault("currency","USD")
    if selected.year<=1:
        raise Http404("History window exceeds supported dates")
    ctx["cost_currency"]=currency
    months=[selected]
    for _ in range(11):
        months.append((months[-1]-timedelta(days=1)).replace(day=1))
    data=monthly_cost_evidence(InfrastructureCostRecord.objects.filter(**filters), months)
    ctx["cost_history_rows"]=[{"month":m,"reported":money(data.get((m,"provider_reported"),{}).get("total"),currency),
        "estimated":money(data.get((m,"estimated"),{}).get("total"),currency)} for m in reversed(months)]
    return ctx


"""Executive read model: one authorized, bounded snapshot query per page.

No source aggregation, infrastructure probes, scheduler dispatch or user-defined
metric keys. Today stock observations and complete UTC flow cohorts are distinct.
"""
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError, PermissionDenied
from django.urls import reverse
from django.db.models import Q, F
from django.utils import timezone
from django.template.defaultfilters import date as template_date
from .access import has_capability, can_enter_internal
from .intelligence_contracts import REGISTRY, FINANCE_ADMIN, Reading, growth_percent
from .intelligence_snapshots import _current_day, _valid_dimension
from .intelligence_reconciliation import WEIGHTED
from .models import MetricSnapshot

# Presentation-only catalog. Authorization always comes from the registry.
SECTIONS = (
    ("Customers & subscriptions", (
        ("customer.registered","Registered customers","bi-people","customers"),
        ("customer.photographers","Photographer profiles","bi-camera","customers"),
        ("customer.clients","Client profiles","bi-person","customers"),
        ("customer.registrations","New retained registrations","bi-person-plus","customers"),
        ("subscription.active","Active subscriptions","bi-credit-card","billing_operations"),
        ("subscription.past_due","Past-due subscriptions","bi-clock","billing_operations"),
    )),
    ("Financial operations", (
        ("finance.issued_invoices","Issued invoices","bi-receipt",None),
        ("finance.completed_payments","Recorded payments","bi-wallet2",None),
        ("finance.gross_payments","Gross recorded payments","bi-cash-stack",None),
        ("finance.refund_volume","Recorded refunds","bi-arrow-counterclockwise",None),
        ("finance.outstanding","Outstanding invoice value","bi-receipt","photographer_intelligence"),
        ("finance.overdue","Overdue invoices","bi-clock",None),
        ("finance.upcoming","Current or future due invoices","bi-calendar",None),
        ("finance.platform_revenue","Platform revenue","bi-graph-up",None),
    )),
    ("People & customer support", (
        ("employee.eligible","Eligible employees","bi-person-check","employees"),
        ("employee.departments","Active departments","bi-diagram-3","employees"),
        ("support.backlog","Active support backlog","bi-ticket-perforated","support_intelligence"),
        ("support.created","New support tickets","bi-ticket","support_intelligence"),
        ("support.response_seconds","First response time","bi-clock","support_intelligence"),
        ("support.resolution_seconds","Resolution time","bi-check-circle","support_intelligence"),
    )),
    ("AI & storage", (
        ("ai.submitted","AI submissions","bi-stars","ai_operations"),
        ("ai.running","Running AI jobs","bi-cpu","ai_operations"),
        ("ai.success_rate","Terminal job success rate","bi-check-circle","ai_operations"),
        ("ai.processing_seconds","Recorded processing time","bi-stopwatch","ai_operations"),
        ("ai.settled_units","Gross settled AI units","bi-lightning","ai_operations"),
        ("storage.logical_bytes","Logical gallery storage","bi-hdd-stack","storage_operations"),
        ("storage.galleries","Consistent retained galleries","bi-images","storage_operations"),
        ("resource.committed_bytes","Committed storage","bi-hdd","storage_operations"),
        ("resource.attempt_starts","Observed attempt starts","bi-cpu","ai_operations"),
        ("resource.cost_pool_coverage","Prior-month reported cost pools","bi-receipt","infrastructure_economics"),
    )),
    ("Platform & communications", (
        ("system.active","Unresolved alerts","bi-activity","system"),
        ("system.dependency_health","Verified healthy critical dependencies","bi-heart-pulse","system"),
        ("system.critical_dependencies_unknown","Unverified critical dependencies","bi-question-circle","system"),
        ("system.active_incidents","Active infrastructure incidents","bi-exclamation-circle","system_incidents"),
        ("system.capabilities_at_risk","Potentially affected capabilities","bi-diagram-3","system_incidents"),
        ("system.public_availability","Observed public availability","bi-globe","system_reliability"),
        ("system.public_coverage","Public monitoring coverage","bi-activity","system_reliability"),
        ("system.mttr_seconds","Mean verified recovery time","bi-stopwatch","system_reliability"),
        ("automation.overdue","Overdue automation jobs","bi-gear","automation_center"),
        ("automation.workflow_overdue","Overdue workflow executions","bi-clock","automation_center"),
        ("automation.exceptions_active","Active automation findings","bi-exclamation-circle","automation_center"),
        ("email.accepted","Accepted email records","bi-envelope","email_operations"),
        ("email.delivery_rate","Delivery evidence rate","bi-envelope-check","email_operations"),
        ("email.attempt_uncertain","Uncertain email attempts","bi-question-circle","email_operations"),
    )),
)
ATTENTION = (
    ("system.critical","Critical unresolved alerts","system",""),
    ("system.critical_incidents","Active SEV1 incidents","system_incidents",""),
    ("support.overdue","Overdue support tickets","tickets","?overdue=1"),
    ("support.urgent_unassigned","Urgent unassigned tickets","tickets","?priority=urgent&unassigned=1"),
    ("approval.pending","Pending approvals","approvals","?status=pending"),
    ("automation.failed","Failed automation jobs","automation_center","?status=failed"),
    ("email.exceptions","Email exceptions","email_exceptions",""),
    ("ai.failed","Failed retained AI jobs","ai_operations",""),
    ("employee.assignment_exceptions","Employee eligibility exceptions","employees",""),
)
TREND_KEYS=("customer.registrations","support.created","ai.submitted","finance.completed_payments")
PERIODS=(7,30,90)


def _allowed(actor,profile,key):
    cap=REGISTRY[key].capability
    return actor.is_superuser if cap==FINANCE_ADMIN else has_capability(actor,cap,profile)


def _load(actor,profile,keys,start,end,stock_baseline):
    permitted={k for k in keys if _allowed(actor,profile,k)}
    if not permitted:
        return {}
    # Current versions only; exact metadata validated after retrieval.
    # Department dimensions are loaded for today only.
    versions=Q(pk__in=[])
    for key in permitted:
        versions |= Q(definition__key=key,definition__version=REGISTRY[key].version)
    rows=MetricSnapshot.objects.filter(versions,
        period_start__gte=start,period_end__lte=end,calculated_at__lte=timezone.now(),
        run__status__in=("succeeded","partial"),
        period_end=F("period_start")+timedelta(days=1)).filter(
        Q(definition__kind="flow") | Q(definition__kind="stock",period_start__in=(end-timedelta(days=1),stock_baseline))
    ).filter(~Q(definition__key="employee.by_department") | Q(period_start=end-timedelta(days=1))).select_related("definition")
    result={}
    for row in rows.iterator(chunk_size=1000):
        contract=REGISTRY[row.definition.key]
        if row.definition.version!=contract.version or any(
            getattr(row.definition,k)!=v for k,v in contract.metadata().items()):
            continue
        if row.period_start!=_current_day(row.period_start).start or row.period_end-row.period_start!=timedelta(days=1):
            continue
        try:
            reading=Reading(contract.key,row.value,row.dimension,row.status)
            if not _valid_dimension(reading):
                continue
        except (ValidationError,ValueError,TypeError,ArithmeticError):
            continue
        result[contract.key,row.period_start,row.dimension]=row
    return result


def _stale(row,now):
    return row.refresh_failed_at is not None or (
        row.definition.kind=="stock" and min(now,row.period_end)-row.calculated_at >
        timedelta(seconds=row.definition.freshness_seconds))


def _format(value,unit,dimension=""):
    if value is None:
        return "Unavailable"
    if unit=="currency":
        return f"{dimension} {value:,.2f}"
    if unit=="percent":
        return f"{value:,.1f}%"
    if unit=="seconds":
        return f"{value/Decimal(3600):,.2f} h" if value>=3600 else f"{value/Decimal(60):,.1f} min"
    if unit=="bytes":
        for suffix,scale in (("TiB",1024**4),("GiB",1024**3),("MiB",1024**2),("KiB",1024)):
            if value>=scale:
                return f"{value/Decimal(scale):,.2f} {suffix}"
        return f"{value:,.0f} B"
    return f"{value:,.0f}"


def _summary(rows,key,starts,now,dimension=""):
    contract=REGISTRY[key]
    if contract.kind=="stock":
        starts=starts[-1:]
    selected=[]
    if contract.kind=="flow" and key in WEIGHTED:
        n,d,scale=WEIGHTED[key]
        pairs=[]
        for start in starts:
            a,b=rows.get((n,start,dimension)),rows.get((d,start,dimension))
            if not a or not b or a.value is None or b.value is None or a.run_id!=b.run_id:
                continue
            if (not b.value and a.value) or (scale==100 and a.value>b.value):
                continue
            pairs.append((a,b))
        coverage=len(pairs)
        den=sum(b.value for a,b in pairs)
        value=sum(a.value for a,b in pairs)*scale/den if coverage==len(starts) and den else None
        selected=[r for pair in pairs for r in pair]
    else:
        selected=[rows[k] for start in starts if (k:=(key,start,dimension)) in rows and rows[k].value is not None]
        coverage=len(selected)
        value=sum(r.value for r in selected) if coverage==len(starts) else None
    stale=any(_stale(r,now) for r in selected)
    return {"value":value,"display":_format(value,contract.unit,dimension),
        "status":("stale" if stale else "measured") if value is not None else "unavailable",
        "coverage":coverage,"expected":len(starts),
        "observed_at":min((r.calculated_at for r in selected),default=None)}



def _format_trend_days(charts):
    """Format each displayed UTC calendar day once per request and label shape.

    All authorized chart rows and dates remain present; no shared cache or
    changes to evidence, locale, scope, or the existing template date filter.
    """
    full, short = {}, {}
    for chart in charts:
        for point in chart["points"]:
            day = point["day"]
            if day not in full:
                full[day] = template_date(day, "M j, Y")
            point["day_label"] = full[day]
            if chart["coverage"]:
                if day not in short:
                    short[day] = template_date(day, "M j")
                point["day_short_label"] = short[day]


def dashboard_intelligence(actor,profile,requested_days):
    # Caller is the authenticated internal decorator; refresh is per request.
    if not can_enter_internal(actor,profile):
        raise PermissionDenied
    n=int(requested_days) if requested_days in ("7","30","90") else 30
    now=timezone.now()
    today=_current_day(now).start
    current=[today-timedelta(days=i) for i in range(n,0,-1)]
    previous=[s-timedelta(days=n) for s in current]
    keys={k for _,cards in SECTIONS for k,*_ in cards}|{k for k,*_ in ATTENTION}|set(TREND_KEYS)|{"employee.by_department"}
    for key in tuple(keys):
        if key in WEIGHTED:
            keys.update(WEIGHTED[key][:2])
    rows=_load(actor,profile,keys,previous[0],today+timedelta(days=1),today-timedelta(days=n))
    # Index observed dimensions once; avoid repeatedly walking every snapshot.
    dimensions={}
    for key,start,dim in rows:
        if dim:
            dimensions.setdefault(key,{}).setdefault(start,set()).add(dim)
    def card(key,label,icon,route):
        contract=REGISTRY[key]
        starts=[today] if contract.kind=="stock" else current
        # Never combine currencies. Show observed currency slices only.
        dims=sorted({dim for start in starts for dim in dimensions.get(key,{}).get(start,())}) if contract.unit=="currency" else [""]
        dims=dims or [""]
        values=[]
        for dim in dims:
            result=_summary(rows,key,starts,now,dim)
            baseline=[today-timedelta(days=n)] if contract.kind=="stock" else previous
            prior=_summary(rows,key,baseline,now,dim)
            change=None
            if key!="resource.cost_pool_coverage" and result["status"]==prior["status"]=="measured":
                change=growth_percent(result["value"],prior["value"])
            result.update(dimension=dim,change=f"{change:+.1f}%" if change is not None else None)
            values.append(result)
        return {"key":key,"label":label,"icon":icon,"definition":contract.description,
            "kind":contract.kind,"values":values,"url":(reverse("internal_ops:"+route)+("?days="+str(n)+("&dependency=platform.incidents" if key=="system.mttr_seconds" else "") if route in ("support_intelligence","system_reliability") else "")) if route else None}
    sections=[]
    for title,specs in SECTIONS:
        cards=[card(*spec) for spec in specs if _allowed(actor,profile,spec[0])]
        if cards:
            sections.append({"title":title,"cards":cards})
    # Presentation hierarchy derives exclusively from already-authorized cards.
    by_key={card["key"]:card for section in sections for card in section["cards"]}
    preferred=("customer.registered","customer.photographers","subscription.active","finance.outstanding","support.backlog","storage.logical_bytes")
    headline=[by_key[k] for k in preferred if k in by_key]
    # Restricted roles receive useful authorized substitutes, never blank restricted slots.
    fallback=("employee.eligible","ai.submitted","system.active","support.created","customer.registrations","subscription.past_due","ai.running","storage.galleries")
    for key in fallback:
        if len(headline)>=6:
            break
        if key in by_key and by_key[key] not in headline:
            headline.append(by_key[key])
    headline_keys={card["key"] for card in headline}
    for section in sections:
        section["secondary"]=[c for c in section["cards"] if c["key"] not in headline_keys]
        section["summary_cards"]=section["cards"][:2]
    attention=[]
    for key,label,route,suffix in ATTENTION:
        if not _allowed(actor,profile,key):
            continue
        result=_summary(rows,key,[today],now)
        attention.append({**result,"label":label,"url":reverse("internal_ops:"+route)+suffix,
            "positive":result["value"] is not None and result["value"]>0})
    # Counts describe indicator types, not distinct incidents or total tickets.
    attention_summary={
        "review":sum(a["positive"] and a["status"]=="measured" for a in attention),
        "stale":sum(a["status"]=="stale" for a in attention),
        "unavailable":sum(a["status"]=="unavailable" for a in attention),
    }
    # Actionable/uncertain indicators first, with deterministic catalog order.
    attention.sort(key=lambda a: 0 if a["positive"] and a["status"]=="measured" else 1 if a["status"]=="stale" else 2 if a["status"]=="unavailable" else 3)
    charts=[]
    for key in TREND_KEYS:
        if not _allowed(actor,profile,key):
            continue
        points=[]
        for start in current:
            result=_summary(rows,key,[start],now)
            points.append({"day":start.date(),**result})
        maximum=max((p["value"] for p in points if p["value"] is not None),default=Decimal(0))
        for p in points:
            p["height"]=max(1,int(100*p["value"]/maximum)) if maximum and p["value"] is not None and p["value"]>0 else 0
        charts.append({"label":REGISTRY[key].label,"points":points,"maximum":_format(maximum,REGISTRY[key].unit),"coverage":sum(p["value"] is not None for p in points)})
    _format_trend_days(charts)
    department_counts={}
    if _allowed(actor,profile,"employee.by_department"):
        for (key,start,dim),row in rows.items():
            if key=="employee.by_department" and start==today and dim.startswith("department:") and row.value is not None:
                department_counts[int(dim.split(":")[1])]={"display":_format(row.value,"count"),"status":"stale" if _stale(row,now) else "measured"}
    return {"headline":headline,"attention_summary":attention_summary,"department_counts":department_counts,"sections":sections,"attention":attention,"charts":charts,"days":n,"periods":PERIODS,
        "start":current[0].date(),"end":current[-1].date(),"today":today.date(),
        "has_snapshots":any(r.value is not None for r in rows.values())}

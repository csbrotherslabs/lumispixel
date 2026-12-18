"""Authorized snapshot-only IW14 workspace; no request-time product fact scans."""
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from .decorators import internal_employee_required
from .intelligence_contracts import REGISTRY, Period, authorize_actor, fresh_actor
from .intelligence_dashboard import _format
from .intelligence_history import load_bounded_history
from .intelligence_reconciliation import WEIGHTED
from .intelligence_snapshots import _current_day
from .iw14_contracts import EXACT_WINDOW_KEYS, MARKETING_FINANCE_KEYS
from .iw14_events import _enabled
from .iw14_privacy import COHORT_FAMILY, cohort_summary
from .iw14_strategy import list_plans, read_plan, target_progress

# A fixed presentation catalog; never accept client-supplied metric keys.
TABS = {
    "overview": ("Overview", "bi-grid", "Business performance at a glance.", (
        ("customer.registrations","New registrations","bi-person-plus"),
        ("growth.activation_rate","Activation rate","bi-lightning"),
        ("growth.observed_active_workspaces_30d","Observed active workspaces","bi-activity"),
        ("growth.activity_retention_rate","Activity retention","bi-arrow-repeat"),
        ("growth.active_workspaces_30d","Eligible active workspaces","bi-people"),
        ("growth.paid_conversion_rate","Paid conversion","bi-credit-card"),
        ("finance.platform_revenue","Platform revenue","bi-cash-stack"),
        ("growth.observed_owner_onboarding_attention","Onboarding review","bi-person-check"),
    ), "customer.registrations"),
    "acquisition": ("Acquisition & Conversion","bi-funnel","Registration, workspace entry and mature activation.", (
        ("customer.registrations","New registrations","bi-person-plus"),
        ("customer.new_photographers","New photographer profiles","bi-camera"),
        ("growth.activation_rate","Activation rate","bi-lightning"),
        ("growth.paid_conversion_rate","Paid conversion","bi-credit-card"),
        ("growth.observed_signup_workspaces","Observed signup workspaces","bi-person"),
        ("growth.observed_enabled_workspaces","Observed existing-account entries","bi-person-check"),
        ("growth.observed_email_verifications","Observed owner verifications","bi-envelope-check"),
        ("growth.observed_onboarding_completions","Observed onboarding completions","bi-check-circle"),
        ("growth.activation_cohort_size","Eligible mature cohort","bi-people"),
        ("growth.activated_workspaces","Activated workspaces","bi-lightning"),
    ),"customer.registrations"),
    "adoption": ("Product Adoption","bi-bar-chart","Successful observed actions, not entitlement-based adoption rates.", (
        ("growth.observed_gallery_workspaces","Gallery creation workspaces","bi-images"),
        ("growth.observed_upload_workspaces","Upload workspaces","bi-cloud-upload"),
        ("growth.observed_crm_workspaces","CRM creation workspaces","bi-person-lines-fill"),
        ("growth.observed_finalized_uploads","Finalized uploads","bi-image"),
        ("growth.observed_workspace_days","Observed creation activity days","bi-calendar"),
        ("growth.observed_events","Observed creation events","bi-activity"),
        ("growth.observed_active_workspaces_30d","Observed active workspaces","bi-people"),
    ),"growth.observed_finalized_uploads"),
    "retention": ("Retention & Customer Health","bi-heart-pulse","Mature retention and review indicators; not predicted churn.", (
        ("growth.activity_retention_rate","Activity retention","bi-arrow-repeat"),
        ("growth.observed_inactive_workspaces_30d","Observed inactive workspaces","bi-clock"),
        ("growth.observed_owner_onboarding_attention","Onboarding review","bi-person-check"),
        ("subscription.paid_churn","Paid churn","bi-credit-card"),
        ("growth.retention_cohort_size","Mature activated cohort","bi-people"),
        ("growth.retained_workspaces","Retained activated workspaces","bi-person-check"),
        ("subscription.paid_retention","Paid retention","bi-arrow-repeat"),
    ),"growth.activity_retention_rate"),
    "marketplace": ("Marketplace & Marketing","bi-shop","Platform booking provenance and verified acquisition evidence.", (
        ("growth.observed_marketplace_bookings","Observed marketplace bookings","bi-calendar-check"),
        ("growth.observed_marketplace_acknowledgements","Observed acknowledgements","bi-check2-circle"),
        ("growth.observed_marketplace_booking_workspaces","Booking workspaces","bi-people"),
        ("growth.marketplace_eligible_supply","Eligible marketplace supply","bi-shop"),
        ("growth.marketplace_search_conversion_rate","Search conversion","bi-funnel"),
        ("growth.marketplace_liquidity_rate","Marketplace liquidity","bi-arrow-repeat"),
        ("growth.attributed_registrations","Attributed registrations","bi-person-plus"),
        ("growth.attributed_activations","Attributed activations","bi-lightning"),
        *((key,REGISTRY[key].label,"bi-wallet2") for key in MARKETING_FINANCE_KEYS),
    ),"growth.observed_marketplace_bookings"),
    "strategy": ("Strategy","bi-bullseye","Governed targets, campaigns, initiatives and experiment proposals.", (),None),
}
# Daily trends may be selected only from this fixed, tab-local catalog.
# Linked cohort counts remain period summaries; rates retain the existing privacy gate.
TREND_KEYS = {
    "overview": ("customer.registrations", "growth.observed_active_workspaces_30d", "growth.activation_rate", "growth.activity_retention_rate"),
    "acquisition": ("customer.registrations", "customer.new_photographers", "growth.activation_rate"),
    "adoption": ("growth.observed_finalized_uploads", "growth.observed_events", "growth.observed_active_workspaces_30d"),
    "retention": ("growth.activity_retention_rate", "growth.observed_inactive_workspaces_30d", "subscription.paid_retention"),
    "marketplace": ("growth.observed_marketplace_bookings", "growth.observed_marketplace_acknowledgements"),
    "strategy": (),
}
# Split the existing catalog by analytical subject, not by invented funnel stages.
METRIC_GROUPS = {
    "overview": (("Growth & engagement", 5), ("Commercial & onboarding", 8)),
    "acquisition": (("Registration & conversion", 4), ("Workspace entry & onboarding", 8), ("Mature activation cohort", 10)),
    "adoption": (("Feature usage", 4), ("Creation activity", 7)),
    "retention": (("Customer health & paid churn", 4), ("Mature retention & subscription evidence", 7)),
    "marketplace": (("Marketplace activity & supply", 6), ("Acquisition & marketing economics", None)),
    "strategy": (),
}


def _metric_groups(tab, specs, cards):
    by_key = {card["key"]: card for card in cards}
    groups = []
    start = 0
    for label, end in METRIC_GROUPS[tab]:
        rows = [by_key[key] for key, _, _ in specs[start:end] if key in by_key]
        if rows:
            groups.append({"label": label, "rows": rows})
        start = end
    return groups


MISSING = {"value":None,"status":"unavailable","calculated_at":None,"run_id":None}


def _can(actor,key):
    try:
        authorize_actor(actor,key)
        return True
    except PermissionDenied:
        return False


def _report(actor, specs, trend_key, period, currency):
    n=(period.end-period.start).days
    days=tuple(Period(period.start+timedelta(days=i),period.start+timedelta(days=i+1)) for i in range(n))
    specs=[spec for spec in specs if _can(actor,spec[0])]
    keys={key for key,_,_ in specs}
    for key in tuple(keys):
        if key in COHORT_FAMILY and all(_can(actor, k) for k in COHORT_FAMILY[key]):
            keys.update(COHORT_FAMILY[key])
        if key in WEIGHTED:
            components=WEIGHTED[key][:2]
            if all(_can(actor,k) for k in components):
                keys.update(components)
    # Bound to the selected tab and one complete period (no facts, no user-defined dimensions).
    daily=load_bounded_history(actor,tuple(sorted(keys)),days,currency) if keys else {}
    exact_keys=tuple(sorted(k for k in keys if REGISTRY[k].kind=="flow"))
    exact=load_bounded_history(actor,exact_keys,(period,),currency) if exact_keys else {}

    def point(data,key,start):
        dim=currency if REGISTRY[key].unit=="currency" else ""
        return data.get((key,start,dim),MISSING)

    def summary(key,data,starts,exact_window=False):
        contract=REGISTRY[key]
        if contract.kind=="stock":
            starts=starts[-1:]
        selected=[]
        if key in WEIGHTED:
            num,den,scale=WEIGHTED[key]
            if not {num,den}.issubset(keys):
                return None,"unavailable",0,len(starts),None
            pairs=[]
            for start in starts:
                a,b=point(data,num,start),point(data,den,start)
                if a["value"] is None or b["value"] is None or a["run_id"] is None or a["run_id"]!=b["run_id"]:
                    continue
                if (not b["value"] and a["value"]) or (scale==100 and a["value"]>b["value"]):
                    continue
                pairs.append((a,b))
            total=sum(b["value"] for a,b in pairs)
            coverage=len(pairs)
            value=sum(a["value"] for a,b in pairs)*scale/total if coverage==len(starts) and total else None
            selected=[r for pair in pairs for r in pair]
        else:
            if contract.kind=="flow" and (key in EXACT_WINDOW_KEYS or contract.unit=="percent") and not exact_window and len(starts)>1:
                return None,"unavailable",0,1,None
            selected=[point(data,key,start) for start in starts]
            selected=[r for r in selected if r["value"] is not None]
            coverage=len(selected)
            value=sum(r["value"] for r in selected) if coverage==len(starts) else None
        status=("stale" if any(r["status"]=="stale" for r in selected) else "measured") if value is not None else "unavailable"
        return value,status,coverage,len(starts),min((r["calculated_at"] for r in selected),default=None)

    starts=[d.start for d in days]
    cards=[]
    for key,label,icon in specs:
        contract=REGISTRY[key]
        if key in COHORT_FAMILY:
            value,status,coverage,expected,observed=cohort_summary(key,daily,exact,starts)
        else:
            value,status,coverage,expected,observed=summary(key,daily,starts)
            # Never sum exact distincts or percentages; fall back to an exact slice only.
            if contract.kind=="flow" and (status=="unavailable" or key in EXACT_WINDOW_KEYS):
                value2,status2,coverage2,expected2,observed2=summary(key,exact,[period.start],True)
                if status2!="unavailable" or key in EXACT_WINDOW_KEYS:
                    value,status,coverage,expected,observed=value2,status2,coverage2,expected2,observed2
        display=_format(value,contract.unit,currency if contract.unit=="currency" else "")
        context=("Last closed-day observation" if contract.kind=="stock" else
                 "Exact reporting window" if expected==1 else f"{coverage}/{expected} closed days")
        cards.append({"key":key,"label":label,"icon":icon,"display":display,"value":value,
            "status":status,"status_label":{"measured":"Measured","stale":"Stale","unavailable":"Unavailable","suppressed":"Small cohort"}[status],
            "variant":{"measured":"success","stale":"warning","unavailable":"neutral","suppressed":"neutral"}[status],
            "definition":contract.description,"context":context,"observed":observed})
    chart=None
    # Only a displayed, authorized metric may be charted. Dependency keys are
    # not an alternative read surface. Preserve exact cohort suppression.
    if trend_key in {key for key, _, _ in specs}:
        points=[]
        # If the linked period family is suppressed, do not expose daily
        # cohort rates through the new trend selector.
        suppressed = trend_key in COHORT_FAMILY and any(
            card["key"] == trend_key and card["status"] == "suppressed" for card in cards)
        for day in days:
            if suppressed:
                value,status=None,"suppressed"
            elif trend_key in COHORT_FAMILY:
                value,status,_,_,_=cohort_summary(trend_key,daily,{},[day.start])
            else:
                value,status,_,_,_=summary(trend_key,daily,[day.start])
            measured = value if status == "measured" else None
            points.append({"date":day.start.date(),"value":measured,
                "display":_format(measured,REGISTRY[trend_key].unit),"status":status})
        known=[p["value"] for p in points if p["value"] is not None]
        chart={"key":trend_key,"label":next(label for key,label,_ in specs if key==trend_key),
               "points":points,"coverage":len(known),"expected":n,"unit":REGISTRY[trend_key].unit}
        if known:
            # Only normalized measured geometry crosses into the canvas; exact
            # values and all evidence states remain in the accessible table.
            low=min(min(known),Decimal(0))
            high=max(max(known),Decimal(0))
            if low==high:
                high=low+Decimal(1)
            span=high-low
            axis=[low, high] if low != 0 else [Decimal(0), high]
            chart["plot"]={"points":[float((p["value"]-low)/span) if p["value"] is not None else None for p in points],
                "zeros":[p["value"]==0 for p in points],"zero":float(-low/span),
                "ticks":[{"position":float((v-low)/span),"label":_format(v,REGISTRY[trend_key].unit)} for v in axis],
                "start":points[0]["date"].strftime("%b %d"),"end":points[-1]["date"].strftime("%b %d")}
    return cards,chart


def _context(request,tab):
    actor=fresh_actor(request.user)
    authorize_actor(actor,"growth.observed_events")
    if tab not in TABS:
        raise Http404
    days=int(request.GET.get("days","30")) if request.GET.get("days","30") in ("7","30","90") else 30
    currency=request.GET.get("currency","USD")
    if currency not in SUPPORTED_CURRENCIES:
        currency="USD"
    end=_current_day(timezone.now()).start
    period=Period(end-timedelta(days=days),end)
    label,_,description,specs,trend=TABS[tab]
    choices=[{"key":key,"label":name} for key,name,_ in specs if key in TREND_KEYS[tab] and _can(actor,key)]
    allowed={choice["key"] for choice in choices}
    requested=request.GET.get("metric",trend)
    trend=requested if requested in allowed else (trend if trend in allowed else (choices[0]["key"] if choices else None))
    cards,chart=_report(actor,specs,trend,period,currency)
    return actor,{"active_nav":"growth","selected_tab":tab,"heading":label,"description":description,
        "tabs":[{"key":k,"label":v[0],"icon":v[1]} for k,v in TABS.items()],
        "days":days,"periods":(7,30,90),"start":period.start.date(),"end":(end-timedelta(days=1)).date(),
        "currency":currency,"currencies":sorted(SUPPORTED_CURRENCIES),"show_currency":any(REGISTRY[c["key"]].unit=="currency" for c in cards),
        "headline":cards[:4],"metrics":cards,"chart":chart,"trend_choices":choices,
        "metric_groups":_metric_groups(tab,specs,cards),
        "review_indicators":[c for c in cards if c["key"] in ("growth.observed_inactive_workspaces_30d","growth.observed_owner_onboarding_attention") and c["status"]=="measured" and c["value"]>0],"capture_enabled":_enabled("IW14_EVENT_PROCESSING_ENABLED"),
        "show_customer":_can(actor,"customer.registrations"),"show_billing":_can(actor,"subscription.active"),
        "show_segments":bool(request.internal_module_access.get("customer_segments"))}


@internal_employee_required
@require_GET
def workspace(request):
    tab=request.GET.get("tab","overview")
    actor,context=_context(request,tab)
    if tab=="strategy":
        context["plans"]=list_plans(actor) if context["capture_enabled"] else ()
    return render(request,"internal_ops/growth/workspace.html",context)


@internal_employee_required
@require_GET
def strategy_detail(request,plan_id):
    actor,context=_context(request,"strategy")
    try:
        plan=read_plan(actor,plan_id)
        progress=target_progress(actor,plan_id) if plan["kind"]=="target" else None
    except (PermissionDenied,ValidationError):
        raise Http404("Strategy proposal unavailable.") from None
    # Present known scalar fields only; never dump payload, digest or owner identifiers.
    hidden={"source_digest","evidence_digest","target_id"}
    facts=[{"label":k.replace("_"," ").capitalize(),"value":REGISTRY[v].label if k in ("metric","guardrail") else v}
           for k,v in plan["payload"].items() if k not in hidden]
    if progress and progress['status']=='measured':
        contract=REGISTRY[plan['payload']['metric']]
        progress['actual_display']=_format(progress['actual'],contract.unit,plan['payload']['dimension'])
    context.update(plan={k:v for k,v in plan.items() if k!='payload'},facts=facts,progress=progress)
    return render(request,"internal_ops/growth/strategy_detail.html",context)

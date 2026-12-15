"""Scoped, bounded cost reads. Separate provenance, currencies and coverage."""
from datetime import timedelta
from decimal import Decimal, localcontext
import re
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.utils import timezone
from .infrastructure_accounting import PROVIDERS, SERVICES, UNITS, month
from .models import InfrastructureCostRecord, InfrastructureRateCard, InfrastructureAllocationRun, InfrastructureCostAllocation
from .pagination import window


def money(value,currency):
    return "Unavailable" if value is None else f"{currency} {value:,.6f}".rstrip("0").rstrip(".")


def scope(request):
    from django.core.exceptions import ValidationError
    raw=request.GET.get("period",(timezone.now().date().replace(day=1)-timedelta(days=1)).strftime("%Y-%m"))
    provider=request.GET.get("provider","")
    service=request.GET.get("service","")
    currency=request.GET.get("currency","")
    try:
        period=month(raw)
    except ValidationError:
        raise Http404("Unknown cost period")
    if provider not in ("",*PROVIDERS) or service not in ("",*SERVICES) or (currency and not re.fullmatch(r"[A-Z]{3}",currency)):
        raise Http404("Unknown cost filter")
    filters={"period":period}
    for k,v in (("provider",provider),("service",service),("currency",currency)):
        if v: filters[k]=v
    return filters,{"cost_period":raw,"cost_provider":provider,"cost_service":service,"cost_currency":currency,
                    "cost_providers":tuple(PROVIDERS.items()),"cost_services":tuple(SERVICES.items())}


def cost_labels(row):
    row["provider_label"]=PROVIDERS.get(row["provider"],"Unknown provider")
    row["service_label"]=SERVICES.get(row["service"],"Unknown service")
    row["unit_label"]=UNITS.get(row.get("unit"),"Unavailable")
    return row


def overview(qs):
    # No actual + estimate total; even the actual subtotal is only imported coverage.
    rows=list(qs.order_by().values("currency","provenance").annotate(total=Sum("amount"),count=Count("pk")).order_by("currency","provenance")[:101])
    currencies={}
    for row in rows:
        c=currencies.setdefault(row["currency"],{"currency":row["currency"],"actual":"Unavailable","estimated":"Unavailable","actual_count":0,"estimate_count":0})
        if row["provenance"]=="provider_reported":
            c.update(actual=money(row["total"],row["currency"]),actual_count=row["count"])
        elif row["provenance"]=="estimated":
            c.update(estimated=money(row["total"],row["currency"]),estimate_count=row["count"])
    breakdown=[]
    for row in qs.order_by().values("provider","service","currency","provenance","behavior").annotate(total=Sum("amount"),count=Count("pk")).order_by("provider","service","currency","provenance","behavior")[:51]:
        row=cost_labels(row)
        row["display"]=money(row["total"],row["currency"])
        row["basis"]="Provider reported" if row["provenance"]=="provider_reported" else "Estimated"
        breakdown.append(row)
    # With one monthly pool per provider/service/currency/provenance, the
    # breakdown is bounded by the selected scope and paginated in the directory.
    return {"currency_totals":list(currencies.values())[:50],"currency_truncated":len(rows)>100 or len(currencies)>50,"has_cost_evidence":bool(currencies),
            "breakdown":breakdown[:50],"breakdown_truncated":len(breakdown)>50}


def cost_context(request,section):
    filters,ctx=scope(request)
    qs=InfrastructureCostRecord.objects.filter(**filters)
    if section=="overview":
        ctx.update(overview(qs))
    elif section=="costs" or section=="units":
        provenance=request.GET.get("provenance","")
        if provenance not in ("","provider_reported","estimated"):
            raise Http404("Unknown cost provenance")
        if provenance: qs=qs.filter(provenance=provenance)
        rows,nav=window(request,qs.values("pk","provider","service","currency","period","provenance","behavior",
            "amount","quantity","unit","rate_card_id","created_at"),("-pk",),key="cursor_cost")
        for row in rows:
            cost_labels(row)
            row["display"]=money(row["amount"],row["currency"])
            row["basis"]="Provider reported" if row["provenance"]=="provider_reported" else "Estimated"
            row["unit_cost"]="Unavailable"
            if row["quantity"] is not None and row["quantity"]>0:
                with localcontext() as decimal_context:
                    decimal_context.prec=60
                    ratio=row["amount"]/row["quantity"]
                    row["unit_cost"]=(f'{row["currency"]} {ratio:.6g}' if 0<ratio<Decimal("0.000001") else money(ratio,row["currency"]))
        ctx.update(cost_rows=rows,cost_nav=nav,cost_provenance=provenance)
    elif section=="rates":
        rows,nav=window(request,InfrastructureRateCard.objects.filter(**filters).values("pk","provider","service","currency","period","unit","unit_rate","created_at"),("-pk",),key="cursor_rate")
        for row in rows:
            cost_labels(row)
            row["display"]=f'{row["currency"]} {row["unit_rate"]:,.8f}'
        ctx.update(rate_rows=rows,rate_nav=nav)
    elif section=="allocations":
        actual=qs.filter(provenance="provider_reported")
        # Aggregate runs once, no join to shares (which would multiply cost).
        runs=InfrastructureAllocationRun.objects.filter(cost_id__in=actual.values("pk"))
        pool_totals={r["currency"]:r["total"] for r in actual.order_by().values("currency").annotate(total=Sum("amount")).order_by("currency")[:51]}
        ctx["currency_truncated"]=len(pool_totals)>50
        pool_totals=dict(list(pool_totals.items())[:50])
        totals={r["cost__currency"]:r for r in runs.filter(cost__currency__in=pool_totals).order_by().values("cost__currency").annotate(
            allocated=Sum("allocated_amount"),unallocated=Sum("unallocated_amount"),covered=Sum("cost__amount"))}
        share_totals={r["run__cost__currency"]:r["total"] for r in InfrastructureCostAllocation.objects.filter(run_id__in=runs.values("pk"),run__cost__currency__in=pool_totals).order_by().values("run__cost__currency").annotate(total=Sum("amount"))}
        ctx["allocation_totals"]=[]
        for currency,total in pool_totals.items():
            t=totals.get(currency)
            allocated=t["allocated"] if t else Decimal(0)
            covered=t["covered"] if t else Decimal(0)
            unallocated=t["unallocated"] if t else Decimal(0)
            ctx["allocation_totals"].append({"currency":currency,"actual":money(total,currency),
                "allocated":money(allocated,currency),"unallocated":money(unallocated,currency),
                "unassigned":money(total-covered,currency),"difference":money(covered-allocated-unallocated,currency),
                "share_difference":money(allocated-share_totals.get(currency,Decimal(0)),currency)})
        raw=request.GET.get("workspace","").strip()
        shares=InfrastructureCostAllocation.objects.filter(run_id__in=runs.values("pk"))
        if raw:
            if not raw.isascii() or not raw.isdigit() or len(raw)>18 or int(raw)<1:
                raise Http404("Unknown workspace")
            shares=shares.filter(workspace_id=int(raw))
        rows,nav=window(request,shares.values("pk","workspace_id","weight","amount","run__unit","run__policy","run__cost__provider",
            "run__cost__service","run__cost__currency","run__policy_version"),("-pk",),key="cursor_allocation")
        for row in rows:
            row.update(provider_label=PROVIDERS.get(row["run__cost__provider"],"Unknown"),
                service_label=SERVICES.get(row["run__cost__service"],"Unknown"),
                display=money(row["amount"],row["run__cost__currency"]),unit_label=UNITS.get(row["run__unit"],"Unknown"))
        ctx.update(allocation_rows=rows,allocation_nav=nav,cost_workspace=raw)
        if raw:
            ctx["workspace_totals"]=[{"currency":r["run__cost__currency"],"display":money(r["total"],r["run__cost__currency"])}
                for r in shares.order_by().values("run__cost__currency").annotate(total=Sum("amount")).order_by("run__cost__currency")[:50]]
    return ctx

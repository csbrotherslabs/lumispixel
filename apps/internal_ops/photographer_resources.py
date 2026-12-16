"""Exact owned-workspace resource profile; every domain independently authorized."""
from datetime import timedelta
from decimal import Decimal
from django.db.models import Count, Sum, Q
from django.utils import timezone
from apps.billing.models import Subscription, SubscriptionCommercialTerms, AIUsagePeriod, PlanAllowance
from .access import Capability, fresh_capability_actor, has_capability
from .data_projection import read_ai_balance
from .storage_intelligence import storage_population, quota_fields, format_bytes
from .ai_processing import job_source, PIPELINES, STATUS
from .intelligence_contracts import Period
from .resource_history import attempt_counts, previous_month
from .infrastructure_intelligence import money
from .models import InfrastructureCostAllocation


def profile_context(actor,workspace):
    actor=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.PHOTOGRAPHER_READ)
    now=timezone.now()
    result={"observed_at":now}
    def allowed(cap):
        return has_capability(actor,cap)
    if allowed(Capability.STORAGE_READ):
        pop=next(iter(storage_population([workspace])),None)
        if pop is not None:
            allowance=None
            # Storage domain is entitled to quota, not commercial price.
            plan=Subscription.objects.filter(photographer_id=workspace).values_list("plan_id",flat=True).first()
            if plan:
                allowance=PlanAllowance.objects.filter(plan_id=plan,key="storage_bytes").first()
            result["storage"]={"logical":format_bytes(pop["logical"]),**quota_fields(pop,allowance)}
    if allowed(Capability.AI_READ):
        pipelines=[]
        for key,label in PIPELINES:
            qs,_,owner,_,queued,running=job_source(key)
            counts=qs.filter(**{owner:workspace}).aggregate(**{
                status:Count("pk",filter=Q(status={"queued":queued,"running":running}.get(status,status))) for status in STATUS})
            pipelines.append({"label":label,**counts})
        periods=list(AIUsagePeriod.objects.filter(account__photographer_id=workspace).order_by("-starts_at","-pk").values(
            "starts_at","ends_at","plan_code_snapshot","included_allowance","allowance_limit_type","included_consumed","included_reserved","purchased_reserved")[:12])
        result["ai"]={"balance":read_ai_balance(workspace),"pipelines":pipelines,
            "attempts":attempt_counts(Period(now-timedelta(days=30),now),workspace),"periods":periods}
    if allowed(Capability.BILLING_READ) and allowed(Capability.FINANCE_PLATFORM_READ):
        terms=SubscriptionCommercialTerms.objects.filter(subscription__photographer_id=workspace,status__in=("active","pending_payment")).order_by("status").values(
            "status","mode","plan__name","currency","billing_interval","catalog_amount_cents","agreed_amount_cents","starts_on","ends_on")[:2]
        rows=[]
        for term in terms:
            currency=term["currency"]
            term.update(agreed=money(Decimal(term["agreed_amount_cents"])/100,currency),
                catalog=money(Decimal(term["catalog_amount_cents"])/100,currency) if term["catalog_amount_cents"] is not None else "Unavailable",
                mode_label=dict(SubscriptionCommercialTerms.Mode.choices).get(term["mode"],"Unknown"),
                status_label=dict(SubscriptionCommercialTerms.Status.choices).get(term["status"],"Unknown"))
            rows.append(term)
        result["commercial"]={"rows":rows}
    if allowed(Capability.INFRASTRUCTURE_COST_READ):
        last=previous_month(now)
        # Closed-month attribution, separate from current commercial proposals.
        shares=InfrastructureCostAllocation.objects.filter(workspace_id=workspace,run__cost__provenance="provider_reported",
            run__cost__period__gte=(last-timedelta(days=365)),run__cost__period__lte=last)
        rows=list(shares.order_by().values("run__cost__period","run__cost__currency").annotate(total=Sum("amount")).order_by("-run__cost__period","run__cost__currency")[:61])
        result["cost"]={"rows":[{"month":r["run__cost__period"],"display":money(r["total"],r["run__cost__currency"])} for r in rows[:60]],
            "truncated":len(rows)>60}
    return result

"""Worker-only observed journey metrics, no claims of complete behavior."""
from collections import Counter
from datetime import datetime, time, timedelta, timezone as utc_timezone
from decimal import Decimal
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone
from .iw14_events import LEASE, _enabled
from .iw14_models import ProductEvent, ProductEventKind as Kind, ProductWorkspaceDay, V1_KINDS
from .models import MetricAggregationLease
from .iw14_contracts import GROWTH_KEYS
from .iw14_cohorts import reconcile_activation

from .iw14_retention import ACTIVITY, reconcile_retention, reconcile_inactivity
from .iw14_marketplace import marketplace_observations
from .iw14_health import onboarding_attention_count

MAX_GROUPS = 20000


def _projection(start, end):
    facts = ProductEvent.objects.filter(occurred_at__gte=start, occurred_at__lt=end)
    if facts.filter(projected_at__isnull=True).exists():
        return None
    source = list(facts.order_by().annotate(day=TruncDate("occurred_at", tzinfo=utc_timezone.utc))
        .values("workspace_id","day","kind").annotate(n=Count("pk"))[:MAX_GROUPS+1])
    projected = list(ProductWorkspaceDay.objects.filter(day__gte=start.date(),day__lt=end.date())
        .order_by().values("workspace_id","day","kind","event_count")[:MAX_GROUPS+1])
    if len(source)>MAX_GROUPS or len(projected)>MAX_GROUPS:
        return None
    expected = {(r["workspace_id"],r["day"],r["kind"]):r["n"] for r in source}
    actual = {(r["workspace_id"],r["day"],r["kind"]):r["event_count"] for r in projected}
    return actual if actual==expected else None


def growth_readings(period):
    from .intelligence_contracts import Reading
    readings = {key:Reading(key,None,status="unavailable") for key in GROWTH_KEYS}
    if not _enabled("IW14_EVENT_PROCESSING_ENABLED"):
        return tuple(readings.values())
    if (period.start.time()!=time.min or period.end.time()!=time.min
            or period.end>timezone.now() or period.end-period.start>timedelta(days=90)):
        return tuple(readings.values())
    lease = MetricAggregationLease.objects.filter(pk=LEASE).values("last_success_at","last_error_code").first()
    if (not lease or not lease["last_success_at"] or lease["last_error_code"]
            or timezone.now()-lease["last_success_at"]>timedelta(hours=1)):
        return tuple(readings.values())

    def put(key,value,certified=False):
        if value is not None and (value or certified):
            readings["growth."+key]=Reading("growth."+key,value)

    observed = _projection(period.start,period.end)
    if observed is not None:
        by_kind=Counter()
        for (_,_,kind),count in observed.items():
            by_kind[kind]+=count
        v1={key:count for key,count in observed.items() if key[2] in V1_KINDS}
        put("observed_events",sum(v1.values()))
        put("observed_workspace_days",len({(w,d) for w,d,_ in v1}))
        for metric,kind in (("observed_signup_workspaces",Kind.WORKSPACE_SIGNUP),
              ("observed_enabled_workspaces",Kind.WORKSPACE_ENABLED),
              ("observed_email_verifications",Kind.OWNER_VERIFIED),
              ("observed_onboarding_completions",Kind.ONBOARDING_COMPLETED),
              ("observed_finalized_uploads",Kind.UPLOAD_FINALIZED)):
            put(metric,by_kind[kind])
        for metric,kinds in (("observed_gallery_workspaces",(Kind.GALLERY_CREATED,)),
              ("observed_upload_workspaces",(Kind.UPLOAD_FINALIZED,)),
              ("observed_crm_workspaces",(Kind.LEAD_CREATED,Kind.CLIENT_CREATED))):
            put(metric,len({w for w,_,kind in observed if kind in kinds}))
        cohort=reconcile_activation(period)
        if cohort is not None and _projection(period.start,period.end+timedelta(days=14)) is not None:
            eligible,activated=cohort
            put("activation_cohort_size",eligible,True)
            put("activated_workspaces",activated,True)
            if eligible:
                put("activation_rate",(Decimal(activated)*100/eligible).quantize(Decimal("0.000001")),True)
        retention = reconcile_retention(period)
        if retention is not None and _projection(period.start, period.end+timedelta(days=60)) is not None:
            eligible, retained = retention
            put("retention_cohort_size", eligible, True)
            put("retained_workspaces", retained, True)
            if eligible:
                put("activity_retention_rate", (Decimal(retained)*100/eligible).quantize(Decimal("0.000001")), True)
    marketplace = marketplace_observations(period)
    if marketplace is not None:
        for key, count in marketplace.items():
            put(key, count)
    put("observed_owner_onboarding_attention", onboarding_attention_count(timezone.now()))
    close=datetime.combine(timezone.now().astimezone(utc_timezone.utc).date(),time.min,tzinfo=utc_timezone.utc)
    activity=_projection(close-timedelta(days=30),close)
    if activity is not None:
        put("observed_active_workspaces_30d",len({w for w,_,k in activity if k in ACTIVITY}))
    inactive = reconcile_inactivity(close)
    if inactive is not None and _projection(close-timedelta(days=60), close) is not None:
        put("observed_inactive_workspaces_30d", len(inactive), True)
    return tuple(readings.values())

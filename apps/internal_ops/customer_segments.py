"""Versioned operational cohorts. Counts from one explicit refresh, not GET."""
from datetime import date, timedelta
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from .access import Capability, fresh_capability_actor
from .customer_command import FILTERS, POPULATION, _boundary, utc_day, metric_allowed, FRESHNESS
from .customer_identity import _facts
from .models import CustomerSegmentSnapshot

VERSION = 1
# (underlying authorized metric, label, explanation)
SEGMENTS = {
    "new_30d": ("operational", "New registrations · 30 days", "Retained operational accounts registered during the last 30 completed UTC days."),
    "onboarding_7d": ("onboarding_incomplete", "Onboarding incomplete · 7+ days", "Current incomplete onboarding and registration before the start of the seventh previous UTC day."),
    **{key: (key, FILTERS[key][0], FILTERS[key][2]) for key in (
        "client_only","photographer_only","dual_profile","membership_only","attention",
        "unverified","onboarding_incomplete","owner_onboarding_incomplete","studio","individual","business_unknown")},
}

def predicate(key, day):
    metric, _, _ = SEGMENTS[key]
    condition = FILTERS[metric][1]
    if key == "new_30d":
        condition &= Q(date_joined__gte=_boundary(day-timedelta(days=30)),date_joined__lt=_boundary(day))
    if key == "onboarding_7d":
        condition &= Q(date_joined__lt=_boundary(day-timedelta(days=7)))
    return condition

def _valid(payload, observed):
    if not isinstance(payload,dict) or set(payload)!={"day","counts","population"}:
        return False
    counts=payload["counts"]
    n=payload["population"]
    return (payload["day"]==utc_day(observed).isoformat() and type(n) is int and n>=0
        and isinstance(counts,dict) and set(counts)==set(SEGMENTS)
        and all(type(v) is int and 0<=v<=n for v in counts.values())
        and sum(counts[k] for k in ("client_only","photographer_only","dual_profile","membership_only"))==n
        and counts["onboarding_7d"]<=counts["onboarding_incomplete"])

def refresh_customer_segments():
    CustomerSegmentSnapshot.objects.get_or_create(version=VERSION)
    started=timezone.now()
    try:
        with transaction.atomic():
            row=CustomerSegmentSnapshot.objects.select_for_update().get(version=VERSION)
            observed=timezone.now()
            day=utc_day(observed)
            counts=_facts().filter(POPULATION).aggregate(population=Count("pk"),**{
                k:Count("pk",filter=predicate(k,day)) for k in SEGMENTS})
            payload={"day":day.isoformat(),"population":counts.pop("population"),"counts":counts}
            if not _valid(payload,observed):
                raise ValidationError("Segment snapshot does not reconcile.")
            row.payload=payload
            row.calculated_at=observed
            row.refresh_failed_at=None
            row.save(update_fields=["payload","calculated_at","refresh_failed_at"])
        return observed
    except Exception:
        CustomerSegmentSnapshot.objects.filter(version=VERSION).filter(
            Q(calculated_at__isnull=True)|Q(calculated_at__lt=started)).update(refresh_failed_at=timezone.now())
        raise

def segment_report(actor):
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_SEGMENTS_READ)
    row=CustomerSegmentSnapshot.objects.filter(version=VERSION).values("payload","calculated_at","refresh_failed_at").first()
    now=timezone.now()
    observed=row["calculated_at"] if row else None
    payload=row["payload"] if observed and observed<=now and _valid(row["payload"],observed) else None
    day=payload["day"] if payload else utc_day(now).isoformat()
    status="unavailable" if payload is None else "stale" if row["refresh_failed_at"] or now-observed>FRESHNESS else "measured"
    cards=[{"key":k,"label":label,"definition":definition,"value":payload["counts"][k] if payload else None}
           for k,(metric,label,definition) in SEGMENTS.items() if metric_allowed(current,metric)]
    return {"segments":cards,"status":status,"day":day,"calculated_at":observed if payload else None,
            "population":payload["population"] if payload else None}

def segment_scope(actor,key,raw_day):
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_SEGMENTS_READ)
    if key not in SEGMENTS:
        raise ValueError("Unknown segment.")
    metric,label,definition=SEGMENTS[key]
    if not metric_allowed(current,metric):
        raise PermissionDenied
    day=date.fromisoformat(raw_day) if raw_day is not None else utc_day(timezone.now())
    # Historical cutoff is only an age/registration boundary, not historical status.
    if day>utc_day(timezone.now()) or day<utc_day(timezone.now())-timedelta(days=90):
        raise ValueError("Unsupported segment date.")
    return metric,label,definition,day,predicate(key,day)

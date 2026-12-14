"""IW6.5 versioned aggregate customer command center; no GET source aggregation.

A single bounded grouped SQL statement observes the current IW6 population.
Publication uses a version-keyed row lock. The payload contains counts only.
"""
from datetime import datetime, time, timedelta, timezone as UTC
from types import MappingProxyType

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Case, Count, DateField, Q, Value, When
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.accounts.models import User, PhotographerProfile
from .access import Capability, fresh_capability_actor, has_capability
from .customer_identity import _facts, POPULATION_KEY, POPULATION_VERSION
from .models import CustomerCommandSnapshot

VERSION = 1
FRESHNESS = timedelta(hours=1)
DAYS = (7, 30, 90)
C = Q(client_profile__isnull=False)
P = Q(photographer_profile__isnull=False)
M = Q(has_member=True)
POPULATION = C | P | M
LOGIN = Q(is_active=True, account_status__in=(User.AccountStatus.ACTIVE,
    User.AccountStatus.PENDING_EMAIL_VERIFICATION, User.AccountStatus.RESTRICTED))
ATTENTION = Q(account_status__in=(User.AccountStatus.PENDING_EMAIL_VERIFICATION,
    User.AccountStatus.RESTRICTED, User.AccountStatus.SUSPENDED,
    User.AccountStatus.SCHEDULED_FOR_DELETION))
STATUS_KEYS = tuple(User.AccountStatus.values) + ("unknown",)
STATUS_LABELS = dict(User.AccountStatus.choices) | {"unknown":"Unknown status"}

# Every displayed count and live drilldown uses the same predicate. No arbitrary
# ORM fields, filters, tenant data or search terms accepted from the browser.
FILTERS = MappingProxyType({
    "operational": ("Operational customers", POPULATION, "Distinct retained platform accounts with a client profile, owner profile or qualifying membership.", None),
    "legacy": ("Legacy registered customers", C|P, "IW5-compatible profile population; excludes membership-only accounts.", None),
    "client_profiles": ("Client profiles", C, "Accounts with a registered client profile, including dual profiles.", None),
    "photographer_profiles": ("Photographer workspaces", P, "Owned photographer profiles; members do not add workspaces.", Capability.PHOTOGRAPHER_READ),
    "client_only": ("Client only", C&~P, "Client profile without photographer ownership; membership may overlap.", None),
    "photographer_only": ("Photographer only", P&~C, "Owner profile without client profile; membership may overlap.", None),
    "dual_profile": ("Dual profile", C&P, "Accounts with both profiles, counted once.", None),
    "membership_only": ("Membership only", ~C&~P&M, "Qualifying linked studio membership, without either profile.", None),
    "member_accounts": ("Studio member accounts", M, "Distinct accounts with qualifying membership; overlaps owner and client counts.", Capability.PHOTOGRAPHER_READ),
    "login_eligible": ("Login-eligible accounts", LOGIN, "Current User.can_login predicate; not activity or engagement.", None),
    "attention": ("Account status needs review", ATTENTION, "Distinct pending-verification, restricted, suspended or scheduled-for-deletion accounts; not a risk score.", None),
    "unverified": ("Email not verified", Q(email_verified=False), "Current email verification flag; separate from account status.", Capability.CUSTOMER_SECURITY_READ),
    "onboarding_incomplete": ("Account onboarding incomplete", Q(onboarding_completed=False), "Current account onboarding flag; not a historical conversion rate.", None),
    "studio": ("Studio-classified workspaces", P&Q(photographer_profile__business_type=PhotographerProfile.BusinessType.STUDIO), "Owned profiles currently classified as studio.", Capability.PHOTOGRAPHER_READ),
    "individual": ("Individual workspaces", P&Q(photographer_profile__business_type=PhotographerProfile.BusinessType.INDIVIDUAL), "Owned profiles currently classified as individual.", Capability.PHOTOGRAPHER_READ),
    "business_unknown": ("Unknown workspace type", P&~Q(photographer_profile__business_type__in=PhotographerProfile.BusinessType.values), "Owned profiles with unrecognized business type.", Capability.PHOTOGRAPHER_READ),
    "owner_onboarding_incomplete": ("Photographer onboarding incomplete", P&Q(photographer_profile__onboarding_completed=False), "Current photographer-profile onboarding flag.", Capability.PHOTOGRAPHER_READ),
    **{"status_"+key:(label, Q(account_status=key) if key!="unknown" else ~Q(account_status__in=User.AccountStatus.values),
                        "Current administrative account status; independent of login eligibility.", None)
       for key,label in STATUS_LABELS.items()},
})


def utc_day(now):
    return now.astimezone(UTC.utc).date()


def _boundary(day):
    return datetime.combine(day, time.min, tzinfo=UTC.utc)


def _collect(now):
    end = utc_day(now)
    start = end-timedelta(days=90)
    # Bucket older and future dates into NULL, keeping the grouped result <=91
    # rows regardless of platform age. Counts include those retained accounts.
    qs = _facts().filter(POPULATION).annotate(bucket=Case(
        When(date_joined__gte=_boundary(start), date_joined__lt=_boundary(end),
             then=TruncDate("date_joined", tzinfo=UTC.utc)),
        default=Value(None), output_field=DateField()))
    grouped = qs.values("bucket").annotate(**{
        "n_"+key:Count("pk", filter=predicate) for key,(_,predicate,_,_) in FILTERS.items()
    }).order_by()
    counts = dict.fromkeys(FILTERS,0)
    daily = {(start+timedelta(days=i)).isoformat():0 for i in range(90)}
    for row in grouped:
        for key in counts:
            counts[key] += row["n_"+key]
        if row["bucket"] is not None:
            daily[row["bucket"].isoformat()] = row["n_operational"]
    return {"population":POPULATION_KEY, "population_version":POPULATION_VERSION,
            "counts":counts, "daily":daily, "end":end.isoformat()}


def _validate(payload, observed):
    if not isinstance(payload,dict) or set(payload)!={"population","population_version","counts","daily","end"}:
        raise ValidationError("Invalid customer snapshot.")
    if payload["population"]!=POPULATION_KEY or payload["population_version"]!=POPULATION_VERSION:
        raise ValidationError("Unexpected population contract.")
    counts,daily=payload["counts"],payload["daily"]
    end=utc_day(observed)
    dates={(end-timedelta(days=i)).isoformat() for i in range(1,91)}
    if (payload["end"]!=end.isoformat() or not isinstance(counts,dict) or set(counts)!=set(FILTERS)
        or not isinstance(daily,dict) or set(daily)!=dates
        or any(type(v) is not int or v<0 for v in (*counts.values(),*daily.values()))):
        raise ValidationError("Invalid customer snapshot dimensions.")
    n=counts["operational"]
    if (n!=sum(counts[k] for k in ("client_only","photographer_only","dual_profile","membership_only"))
        or counts["legacy"]!=n-counts["membership_only"]
        or counts["client_profiles"]!=counts["client_only"]+counts["dual_profile"]
        or counts["photographer_profiles"]!=counts["photographer_only"]+counts["dual_profile"]
        or n!=sum(counts["status_"+k] for k in STATUS_KEYS)
        or counts["photographer_profiles"]!=sum(counts[k] for k in ("studio","individual","business_unknown"))
        or counts["attention"]!=sum(counts["status_"+k] for k in (
            "pending_email_verification","restricted","suspended","scheduled_for_deletion"))
        or counts["member_accounts"]<counts["membership_only"] or sum(daily.values())>n
        or any(v>n for v in counts.values())
        or counts["owner_onboarding_incomplete"]>counts["photographer_profiles"]):
        raise ValidationError("Customer snapshot does not reconcile.")


def refresh_customer_command():
    """Trusted explicit management/worker entry, not an HTTP action.

    Lock the version row and collect in one SQL statement. Roll back on error;
    retain previous measured payload and mark failed refresh after rollback.
    """
    CustomerCommandSnapshot.objects.get_or_create(version=VERSION)
    started=timezone.now()
    try:
        with transaction.atomic():
            row=CustomerCommandSnapshot.objects.select_for_update().get(version=VERSION)
            observed=timezone.now()
            payload=_collect(observed)
            _validate(payload,observed)
            row.payload=payload
            row.calculated_at=observed
            row.refresh_failed_at=None
            row.save(update_fields=["payload","calculated_at","refresh_failed_at"])
        return observed
    except Exception:
        CustomerCommandSnapshot.objects.filter(version=VERSION).filter(
            Q(calculated_at__isnull=True)|Q(calculated_at__lt=started)).update(refresh_failed_at=timezone.now())
        raise


def metric_allowed(actor,key):
    cap=FILTERS[key][3]
    return cap is None or has_capability(actor,cap)


def command_snapshot(actor,days=30):
    """Authorize fresh actor; read exactly one snapshot. No raw payload returned."""
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ)
    if type(days) is not int or days not in DAYS:
        raise ValueError("Unsupported reporting period.")
    row=CustomerCommandSnapshot.objects.filter(version=VERSION).values(
        "payload","calculated_at","refresh_failed_at").first()
    payload=None
    observed=row["calculated_at"] if row else None
    now=timezone.now()
    if observed and observed<=now:
        try:
            _validate(row["payload"],observed)
            payload=row["payload"]
        except ValidationError:
            pass
    status="unavailable" if payload is None else (
        "stale" if row["refresh_failed_at"] or now-observed>FRESHNESS else "measured")
    metrics={}
    for key,(label,_,definition,_) in FILTERS.items():
        if metric_allowed(current,key):
            metrics[key]={"key":key,"label":label,"definition":definition,
                          "value":payload["counts"][key] if payload is not None else None}
    trend=[]
    if payload is not None:
        for date,value in sorted(payload["daily"].items())[-days:]:
            trend.append({"date":date,"value":value})
    return {"status":status,"calculated_at":observed if payload is not None else None,
            "refresh_failed":bool(row and row["refresh_failed_at"]),
            "metrics":metrics,"trend":trend,
            "registrations":sum(d["value"] for d in trend) if payload is not None else None,
            "period_end":payload["end"] if payload is not None else None,"days":days}


# These predicates individually imply the operational population. Avoid a
# redundant three-branch OR when selecting a narrower live directory cohort.
_POPULATION_KEYS = frozenset(("operational","legacy","client_profiles","photographer_profiles",
    "client_only","photographer_only","dual_profile","membership_only","member_accounts",
    "studio","individual","business_unknown","owner_onboarding_incomplete"))


def _authorized_cohort_predicates(actor,key,*,start=None,end=None,additional_keys=()):
    """Resolve and authorize the entire live scope once, before selection."""
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ)
    keys=(key,*additional_keys)
    if any(k not in FILTERS or not metric_allowed(current,k) for k in keys):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    # Intersect authorized filters. A narrower population predicate is enough
    # to establish operational membership, but never broadens the primary key.
    narrower=any(k in _POPULATION_KEYS and k!="operational" for k in keys)
    # A profile-implying filter also implies the legacy C|P population.
    # Membership-only and member_accounts do not imply it.
    profile_narrower=any(k in ("client_profiles","photographer_profiles","client_only",
        "photographer_only","dual_profile","studio","individual","business_unknown",
        "owner_onboarding_incomplete") for k in keys)
    predicates=[FILTERS[k][1] for k in keys
                if not (k=="operational" and narrower or k=="legacy" and profile_narrower)]
    if not any(k in _POPULATION_KEYS for k in keys):
        predicates.append(POPULATION)
    if start is not None or end is not None:
        if (key!="operational" or start is None or end is None or
                (end-start).days not in (1,*DAYS) or end>utc_day(timezone.now())):
            raise ValueError("Unsupported registration range.")
        predicates.append(Q(date_joined__gte=_boundary(start),date_joined__lt=_boundary(end)))
    return tuple(predicates)


def _profile_implication(node, profile):
    """Fold only existence facts guaranteed by a positive profile search.

    All other predicates, including negations, status, membership and date
    conditions, remain intact. Boolean constants never reach the ORM.
    """
    if not isinstance(node, Q):
        if node[0] == profile + "__isnull":
            return not node[1]
        return node
    children = [_profile_implication(child, profile) for child in node.children]
    if node.connector == Q.AND:
        if any(child is False for child in children):
            result = False
        else:
            remaining = [child for child in children if child is not True]
            result = Q(*remaining) if remaining else True
    elif node.connector == Q.OR:
        if any(child is True for child in children):
            result = True
        else:
            remaining = [child for child in children if child is not False]
            result = Q(*remaining, _connector=Q.OR) if remaining else False
    else:
        # No XOR exists in the cohort registry. Keep unexpected predicates
        # unchanged rather than introducing an unsafe simplification.
        return node
    if node.negated:
        return not result if isinstance(result, bool) else ~result
    return result


def _cohort_queryset(predicates, *, matched_profile=None):
    """Build the same authorized scope, optionally with a proven source fact.

    matched_profile is only valid when the caller also applies a positive
    search predicate on that profile in the same SQL branch.
    """
    qs = _facts()
    for predicate in predicates:
        condition = (_profile_implication(predicate, matched_profile)
                     if matched_profile else predicate)
        if condition is False:
            return qs.none()
        if condition is not True:
            qs = qs.filter(condition)
    return qs


def live_cohort(actor,key,*,start=None,end=None,additional_keys=()):
    """Authorized current-state queryset; not a global per-request count."""
    return _cohort_queryset(_authorized_cohort_predicates(
        actor, key, start=start, end=end, additional_keys=additional_keys))

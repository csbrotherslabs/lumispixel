"""UTC hour/day evidence rollups. Source scans are worker-only."""
from collections import defaultdict
from datetime import timedelta, timezone as utc
from decimal import Decimal
from django.db import transaction
from django.db.models import OuterRef, Subquery, Exists, Q, F
from .monitoring_db import database_budget
from django.utils import timezone

from .models import (HealthObservation, SystemHealthRollup, MetricAggregationLease,
                     IncidentEvent, SystemIncident, DependencyHealthState)
from .monitoring_contracts import registry, display_status, safe_metrics
from .intelligence_contracts import Reading
from .access import Capability, has_capability

VERSION = 1
MAX_OBSERVATIONS = 100000
MAX_EVENTS = 10000
PUBLIC = "platform.public_live"
INCIDENTS = "platform.incidents"
DIRECT = frozenset(("platform.database", "platform.celery_broker", "platform.gallery_storage",
    "platform.application_http", "platform.public_live", "platform.public_ready", "platform.cdn_delivery",
    "platform.beat_process", "platform.email_reconciliation"))
CAPACITY = {"platform.host_cpu": ("busy_basis_points", None),
    "platform.host_memory": ("available_bytes", "total_bytes"),
    "platform.host_disk": ("used_bytes", "total_bytes"),
    "platform.database_pool": ("used_connections", "connection_limit"),
    "platform.redis_memory": ("used_bytes", "limit_bytes")}
ADDITIVE = ("samples", "healthy", "failed", "unknown", "latency_count", "latency_sum_ms",
    "capacity_count", "capacity_sum_bp", "rx_count", "rx_sum", "tx_count", "tx_sum")
MAXIMA = ("latency_max_ms", "capacity_max_bp", "rx_max", "tx_max")


def hour(value):
    return value.astimezone(utc.utc).replace(minute=0, second=0, microsecond=0)


def day(value):
    return hour(value).replace(hour=0)


def empty():
    return dict.fromkeys(ADDITIVE + MAXIMA, 0)


def capacity_bp(key, metrics):
    if key not in CAPACITY:
        return None
    numerator, denominator = CAPACITY[key]
    a, b = metrics.get(numerator), metrics.get(denominator) if denominator else 10000
    if type(a) is not int or type(b) is not int or a < 0 or b <= 0:
        return None
    if key == "platform.host_memory":
        if a > b:
            return None
        a = b-a
    elif key != "platform.redis_memory" and a > b:
        return None
    return a*10000//b


def summarize_slots(key, rows):
    result = empty()
    for row in rows:
        result["samples"] += 1
        status, latency, metrics = row["status"], row["latency_ms"], row["metrics"]
        if key in DIRECT and status in ("healthy", "unhealthy", "degraded"):
            result["healthy" if status == "healthy" else "failed"] += 1
        else:
            result["unknown"] += 1
        if status in ("healthy", "unhealthy", "degraded") and type(latency) is int and latency >= 0:
            result["latency_count"] += 1
            result["latency_sum_ms"] += latency
            result["latency_max_ms"] = max(result["latency_max_ms"], latency)
        if status == "observed":
            bp = capacity_bp(key, metrics)
            if bp is not None:
                result["capacity_count"] += 1
                result["capacity_sum_bp"] += bp
                result["capacity_max_bp"] = max(result["capacity_max_bp"], bp)
            for name in ("rx", "tx"):
                value = metrics.get(name+"_bytes_per_second")
                if type(value) is int and value >= 0:
                    result[name+"_count"] += 1
                    result[name+"_sum"] += value
                    result[name+"_max"] = max(result[name+"_max"], value)
    return result


def combine(rows):
    result = empty()
    for row in rows:
        for k in ADDITIVE:
            result[k] += row[k]
        for k in MAXIMA:
            result[k] = max(result[k], row[k])
    return result


def write_summaries(grain, start, end, summaries, now):
    """One existing-row read plus batched upsert, under the coordinator lock."""
    existing = {(r.dependency,r.period_start):r for r in SystemHealthRollup.objects.filter(
        grain=grain,version=VERSION,period_start__gte=start,period_start__lt=end)}
    changed = []
    for (key,stamp), summary in summaries.items():
        old = existing.get((key,stamp))
        if old is None or (old.calculated_at <= now and old.summary != summary):
            changed.append(SystemHealthRollup(dependency=key,version=VERSION,grain=grain,
                period_start=stamp,calculated_at=now,summary=summary))
    SystemHealthRollup.objects.bulk_create(changed, update_conflicts=True,
        unique_fields=["dependency","version","grain","period_start"],
        update_fields=["summary","calculated_at"],batch_size=250)
    return len(changed)


def incident_day(start):
    end = start+timedelta(days=1)
    kinds = ("detected", "relapsed", "acknowledge", "recovery_verified", "resolved", "resolve", "close")
    previous = IncidentEvent.objects.filter(incident_id=OuterRef("incident_id"),
        kind__in=("detected", "relapsed"), created_at__lte=OuterRef("created_at"), pk__lt=OuterRef("pk")).order_by("-created_at", "-pk")
    earlier = SystemIncident.objects.filter(dependency=OuterRef("incident__dependency"),
        closed_at__lte=OuterRef("incident__detected_at")).exclude(pk=OuterRef("incident_id"))
    rows = list(IncidentEvent.objects.filter(created_at__gte=start, created_at__lt=end, kind__in=kinds)
        .annotate(cycle_start=Subquery(previous.values("created_at")[:1]), recurrent=Exists(earlier))
        .values("kind", "created_at", "cycle_start", "recurrent", "incident__first_failure_at")[:MAX_EVENTS+1])
    if len(rows)>MAX_EVENTS:
        raise ValueError("Incident aggregation batch exceeds bound")
    result = dict.fromkeys(("incident_count", "recurrences", "relapses", "recovered", "resolved",
        "mttd_count", "mttd_sum_ms", "mtta_count", "mtta_sum_ms", "mttr_count", "mttr_sum_ms"), 0)
    for row in rows:
        kind = row["kind"]
        metric, origin = None, None
        if kind == "detected":
            result["incident_count"] += 1
            result["recurrences"] += int(row["recurrent"])
            metric, origin = "mttd", row["incident__first_failure_at"]
        elif kind == "relapsed":
            result["relapses"] += 1
        elif kind == "acknowledge":
            metric, origin = "mtta", row["cycle_start"]
        elif kind == "recovery_verified":
            result["recovered"] += 1
            metric, origin = "mttr", row["cycle_start"]
        elif kind == "resolve":
            result["resolved"] += 1
        if metric and origin and origin <= row["created_at"]:
            result[metric+"_count"] += 1
            result[metric+"_sum_ms"] += int((row["created_at"]-origin)/timedelta(milliseconds=1))
    return result, bool(rows)


@transaction.atomic
def capture(now=None, *, repair_end=None):
    with database_budget(statement_ms=10000,lock_ms=2000):
        return _capture(now,repair_end=repair_end)


def _capture(now=None, *, repair_end=None):
    now = now or timezone.now()
    end = hour(now) if repair_end is None else repair_end
    if timezone.is_naive(end) or end != hour(end) or not hour(now)-timedelta(days=5) <= end <= hour(now):
        raise ValueError("Invalid bounded UTC repair end")
    # Revisit 26 completed hours to accommodate the 24h external replay window.
    # Older periods are never re-created from pruned raw evidence.
    start = end-timedelta(hours=26)
    lease = MetricAggregationLease.objects.select_for_update().get_or_create(key="iw11-reliability")[0]
    slot = now.replace(minute=now.minute//15*15, second=0, microsecond=0)
    if repair_end is None and lease.last_slot and lease.last_slot >= slot:
        return {"status":"duplicate"}
    contracts = {c.key:c for c in registry()}
    # Source-time range includes delayed internal evidence even when collected after the repaired hour.
    source_range = Q(source_observed_at__gte=start,source_observed_at__lt=end) | Q(
        source_observed_at__isnull=True,observed_at__gte=start,observed_at__lt=end)
    raw = list(HealthObservation.objects.filter(source_range,observed_at__lte=now,
        dependency__in=contracts).order_by().values(
        "pk","dependency","contract_version","observed_at","source_observed_at","status","latency_ms","metrics")[:MAX_OBSERVATIONS+1])
    if len(raw)>MAX_OBSERVATIONS:
        raise ValueError("Health aggregation batch exceeds bound")
    # Fixed UTC minute bins, not time-weighted uptime. Worst direct outcome in
    # a minute wins; repeated source timestamps never increase coverage.
    bins = {}
    rank = {"unhealthy":3,"degraded":3,"healthy":2,"observed":2,"unavailable":1,"not_configured":0}
    for row in raw:
        c = contracts[row["dependency"]]
        stamp = row["source_observed_at"] or row["observed_at"]
        if row["contract_version"] != c.version or not start <= stamp < end or stamp > row["observed_at"]:
            continue
        row["metrics"] = safe_metrics(c,row["metrics"])
        minute = stamp.replace(second=0,microsecond=0)
        key = (c.key,minute)
        old = bins.get(key)
        if old is None or (rank.get(row["status"],0),stamp,row["pk"]) > (
            rank.get(old["status"],0),old["source_observed_at"] or old["observed_at"],old["pk"]):
            bins[key] = row
    groups = defaultdict(list)
    for (key,minute), row in bins.items():
        groups[key,hour(minute)].append(row)
    hourly_changed = write_summaries("hour",start,end,
        {key:summarize_slots(key[0],rows) for key,rows in groups.items()},now)
    # One range read for every completed day touched by the repair window.
    day_start, day_end = day(start),day(end)
    hourly = defaultdict(list)
    for key,stamp,summary in SystemHealthRollup.objects.filter(grain="hour",version=VERSION,
            period_start__gte=day_start,period_start__lt=day_end).values_list("dependency","period_start","summary"):
        hourly[key,day(stamp)].append(summary)
    daily = {key:combine(summaries) for key,summaries in hourly.items()}
    represented_days = {stamp for _,stamp in daily}
    for offset in range((day_end-day_start).days):
        stamp = day_start+timedelta(days=offset)
        summary, any_events = incident_day(stamp)
        if stamp in represented_days or any_events:
            daily[INCIDENTS,stamp] = summary
    daily_changed = write_summaries("day",day_start,day_end,daily,now)
    if repair_end is None:
        lease.last_slot, lease.last_success_at, lease.last_error_code = slot,now,""
        lease.save(update_fields=["last_slot","last_success_at","last_error_code"])
    return {"status":"succeeded","hourly_changed":hourly_changed,"daily_changed":daily_changed}


def prune_rollups(now=None, limit=1000):
    now = now or timezone.now()
    if not 1<=limit<=5000:
        raise ValueError("Invalid rollup retention batch")
    from django.db.models import Q
    with transaction.atomic():
        MetricAggregationLease.objects.select_for_update().get_or_create(key="iw11-reliability")
        ids = list(SystemHealthRollup.objects.filter(
            Q(grain="hour",period_start__lt=hour(now)-timedelta(days=90)) |
            Q(grain="day",period_start__lt=day(now)-timedelta(days=730)))
            .order_by("period_start","pk").values_list("pk",flat=True)[:limit])
        return SystemHealthRollup.objects.filter(pk__in=ids).delete()[0]


def ratio(a,b,scale=1):
    return Decimal(a)*scale/Decimal(b) if b else None


def reading(key,value):
    return Reading("system."+key,value,status="measured" if value is not None else "unavailable")


def executive_readings(actor, period=None, now=None):
    """Global IW5 metrics; restricted engineering/support readers cannot see them."""
    now = now or timezone.now()
    allowed = actor is None or has_capability(actor, Capability.SYSTEM_ALERT_ANY)
    stock = dict.fromkeys(("dependency_health","critical_dependencies_unknown","active_incidents","critical_incidents","capabilities_at_risk"))
    flow = dict.fromkeys(("public_availability","public_coverage","public_healthy_minutes","public_observed_minutes","public_expected_minutes",
        "incident_count","incident_recurrences","incident_relapses","mttd_seconds","mtta_seconds","mttr_seconds",
        "mttd_count","mtta_count","mttr_count","mttd_total_seconds","mtta_total_seconds","mttr_total_seconds"))
    if allowed:
        contracts = {c.key:c for c in registry()}
        latest = {r.dependency:r.observation for r in DependencyHealthState.objects.filter(
            dependency__in=contracts).select_related("observation")}
        critical = [c for c in contracts.values() if c.critical]
        states = [display_status(c,latest.get(c.key),now) for c in critical]
        known = sum(s in ("healthy","unhealthy","degraded") for s in states)
        stock["dependency_health"] = states.count("healthy") if known else None
        stock["critical_dependencies_unknown"] = len(critical)-known
        active = list(SystemIncident.objects.filter(closed_at__isnull=True).exclude(status="resolved").values_list("dependency","severity"))
        stock["active_incidents"] = len(active)
        stock["critical_incidents"] = sum(s=="sev1" for _,s in active)
        stock["capabilities_at_risk"] = len({cap for key,_ in active if key in contracts for cap in contracts[key].capabilities})
        if period is not None and period.start==day(period.start) and period.end==period.start+timedelta(days=1) and period.end<=day(now):
            daily = {r.dependency:r.summary for r in SystemHealthRollup.objects.filter(grain="day",version=VERSION,
                period_start=period.start,dependency__in=(PUBLIC,INCIDENTS))}
            public = daily.get(PUBLIC)
            if public:
                good, observed = public["healthy"], public["healthy"]+public["failed"]
                flow.update(public_healthy_minutes=good,public_observed_minutes=observed,public_expected_minutes=1440,
                    public_availability=ratio(good,observed,100),public_coverage=ratio(observed,1440,100))
            inc = daily.get(INCIDENTS)
            if inc:
                flow.update(incident_count=inc["incident_count"],incident_recurrences=inc["recurrences"],incident_relapses=inc["relapses"])
                for key in ("mttd","mtta","mttr"):
                    count, total = inc[key+"_count"], Decimal(inc[key+"_sum_ms"])/1000
                    flow[key+"_count"],flow[key+"_total_seconds"],flow[key+"_seconds"] = count,total,ratio(total,count)
    return tuple(reading(k,v) for k,v in {**stock,**flow}.items())


def history_points(user, actor, key, days_count, now=None):
    """Only scoped, allowlisted rollups; no raw history scan in HTTP."""
    from django.http import Http404
    from .access import can_view_system_key
    contracts = {c.key:c for c in registry()}
    if (key not in contracts and key != INCIDENTS) or not can_view_system_key(user,key,actor) or days_count not in (7,30,90):
        raise Http404("History not found")
    if not has_capability(user,Capability.SYSTEM_INCIDENT_READ,actor):
        raise Http404("History not found")
    end = day(now or timezone.now())
    start = end-timedelta(days=days_count)
    rows = {r.period_start:r.summary for r in SystemHealthRollup.objects.filter(dependency=key,
        version=VERSION,grain="day",period_start__gte=start,period_start__lt=end)}
    result = []
    for offset in range(days_count):
        stamp = start+timedelta(days=offset)
        data = rows.get(stamp)
        values = {}
        if data is not None and key == INCIDENTS:
            for metric in ("incident_count","recurrences","relapses","recovered","resolved"):
                values[metric] = data[metric]
            for metric in ("mttd","mtta","mttr"):
                values[metric+"_seconds"] = ratio(data[metric+"_sum_ms"],data[metric+"_count"],Decimal("0.001"))
        elif data is not None:
            values["samples"] = data["samples"]
            if key in DIRECT:
                values["observed_availability"] = ratio(data["healthy"],data["healthy"]+data["failed"],100)
                values["definitive_minutes"] = data["healthy"]+data["failed"]
            if key == PUBLIC:
                values["coverage_percent"] = ratio(data["healthy"]+data["failed"],1440,100)
            if data["latency_count"]:
                values["mean_latency_ms"] = ratio(data["latency_sum_ms"],data["latency_count"])
                values["max_latency_ms"] = data["latency_max_ms"]
            if data["capacity_count"]:
                values["mean_capacity_percent"] = ratio(data["capacity_sum_bp"],data["capacity_count"],Decimal("0.01"))
                values["max_capacity_percent"] = Decimal(data["capacity_max_bp"])/100
            for name in ("rx","tx"):
                if data[name+"_count"]:
                    values[name+"_mean_bytes_per_second"] = ratio(data[name+"_sum"],data[name+"_count"])
                    values[name+"_max_bytes_per_second"] = data[name+"_max"]
        result.append({"day":stamp.date(),"status":"observed" if data is not None else "unavailable","values":values})
    return result

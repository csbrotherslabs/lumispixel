"""Snapshot-only history; daily cohorts are disjoint, stocks are never summed."""
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models import F, Q
from django.utils import timezone
from .intelligence_contracts import Period, authorize, require_elapsed_period, growth_percent, Reading, fresh_actor, authorize_actor
from .models import MetricSnapshot
from .intelligence_snapshots import _current_day, _valid_dimension
from .intelligence_reconciliation import WEIGHTED


def days(period, maximum=90):
    require_elapsed_period(period)
    if (period.start != _current_day(period.start).start or
            period.end != _current_day(period.end).start or
            period.end-period.start > timedelta(days=maximum)):
        raise ValidationError("Use complete UTC days within the supported range.")
    return tuple(Period(period.start+timedelta(days=i),period.start+timedelta(days=i+1))
                 for i in range((period.end-period.start).days))


def _load(user, keys, buckets):
    """One bounded snapshot query per authorized metric, never per day."""
    now=timezone.now()
    result={}
    for key in keys:
        contract=authorize(user,key)
        rows=MetricSnapshot.objects.filter(definition__key=key,definition__version=contract.version,
            period_start__gte=buckets[0].start,period_end__lte=buckets[-1].end,calculated_at__lte=now,
            run__status__in=("succeeded","partial"),
            **{"definition__"+field:value for field,value in contract.metadata().items()})
        # Restrict exact day grain in Python, never compose overlapping windows.
        allowed={(b.start,b.end) for b in buckets}
        for row in rows.values("period_start","period_end","dimension","value","status","calculated_at","refresh_failed_at","run_id"):
            if (row["period_start"],row["period_end"]) not in allowed:
                continue
            reading=Reading(key,row["value"],row["dimension"],row["status"])
            if not _valid_dimension(reading):
                raise ValidationError("Invalid persisted metric dimension.")
            reference=min(now,row["period_end"]) if contract.kind=="stock" else row["calculated_at"]
            # Historical flows are as observed, not a guarantee of current source truth.
            stale=row["refresh_failed_at"] is not None or reference-row["calculated_at"]>timedelta(seconds=contract.freshness_seconds)
            if stale and row["status"]=="measured":
                row["status"]="stale"
            result[key,row["period_start"],row["dimension"]]=row
    return result


def _point(rows,key,bucket,dimension):
    row=rows.get((key,bucket.start,dimension))
    return {"start":bucket.start,"end":bucket.end,"value":row["value"] if row else None,
            "status":row["status"] if row else "unavailable",
            "calculated_at":row["calculated_at"] if row else None}


def trend(user,key,period,dimension=""):
    buckets=days(period)
    rows=_load(user,(key,),buckets)
    return tuple(_point(rows,key,b,dimension) for b in buckets)


def reduce_loaded_history(key, buckets, rows, dimension=""):
    """Canonical reduction of already-authorized, validated daily snapshots.

    Return the existing summary and its contributing rows for lineage; callers
    must separately enforce exact-window distincts and linked-cohort privacy.
    Never use on request-supplied rows or to bypass source authorization.
    """
    from .intelligence_contracts import REGISTRY
    from .iw14_contracts import EXACT_WINDOW_KEYS
    contract = REGISTRY[key]
    if key in EXACT_WINDOW_KEYS:
        raise ValidationError("Exact-window metric cannot be composed from days.")
    if contract.kind == "stock":
        point = _point(rows, key, buckets[-1], dimension)
        row = rows.get((key, buckets[-1].start, dimension))
        return ({**point, "coverage": int(point["value"] is not None), "expected": 1,
                 "method": "last_day_observation"}, (row,) if point["value"] is not None else ())
    if key in WEIGHTED:
        num, den, scale = WEIGHTED[key]
        pairs = []
        for bucket in buckets:
            n = rows.get((num, bucket.start, dimension))
            d = rows.get((den, bucket.start, dimension))
            if (not n or not d or n["value"] is None or d["value"] is None
                    or n["run_id"] is None or n["run_id"] != d["run_id"]):
                continue
            if (d["value"] == 0 and n["value"] != 0) or (scale == 100 and n["value"] > d["value"]):
                continue
            pairs.append((n, d))
        coverage = len(pairs)
        if coverage != len(buckets):
            return ({"value": None, "status": "unavailable", "coverage": coverage,
                     "expected": len(buckets), "method": "weighted"}, ())
        total = sum(n["value"] for n, d in pairs)
        count = sum(d["value"] for n, d in pairs)
        value = (Decimal(total)*scale/count).quantize(Decimal("0.000001")) if count else None
        used = tuple(r for pair in pairs for r in pair)
        stale = any(r["status"] == "stale" for r in used)
        return ({"value": value, "status": ("stale" if stale else "measured") if value is not None else "unavailable",
                 "coverage": coverage, "expected": len(buckets), "method": "weighted",
                 "oldest_observation": min(r["calculated_at"] for r in used)}, used if value is not None else ())
    if contract.unit not in ("count", "currency", "seconds", "bytes"):
        return ({"value": None, "status": "unavailable", "coverage": 0,
                 "expected": len(buckets), "method": "unsupported"}, ())
    return reduce_additive_rows((rows.get((key, b.start, dimension)) for b in buckets), len(buckets))


def reduce_additive_rows(points, expected):
    """Complete disjoint values only; supports a signed domain-derived flow."""
    known = [p for p in points if p is not None and p["value"] is not None]
    complete = len(known) == expected
    value = sum(p["value"] for p in known) if complete else None
    return ({"value": value, "status": ("stale" if any(p["status"] == "stale" for p in known) else "measured") if complete else "unavailable",
             "coverage": len(known), "expected": expected, "method": "sum_disjoint_days",
             "oldest_observation": min((p["calculated_at"] for p in known), default=None)},
            tuple(known) if complete else ())


def summarize(user,key,period,dimension=""):
    contract=authorize(user,key)
    buckets=days(period)
    from .iw14_contracts import EXACT_WINDOW_KEYS
    if key in EXACT_WINDOW_KEYS:
        from .intelligence_snapshots import read_snapshot
        row=next((r for r in read_snapshot(user,key,period) if r["dimension"]==dimension),None)
        return {"value":row["value"] if row else None,"status":row["status"] if row else "unavailable",
                "coverage":int(bool(row and row["value"] is not None)), "expected":1,
                "method":"exact_window_distinct","calculated_at":row["calculated_at"] if row else None}
    if contract.kind == "stock":
        buckets = buckets[-1:]
        keys = (key,)
    elif key in WEIGHTED:
        keys = WEIGHTED[key][:2]
        for dependency in keys:
            authorize(user, dependency)
    elif contract.unit not in ("count", "currency", "seconds", "bytes"):
        return reduce_loaded_history(key, buckets, {}, dimension)[0]
    else:
        keys = (key,)
    return reduce_loaded_history(key, buckets, _load(user, keys, buckets), dimension)[0]


def compare(user,key,period,dimension=""):
    current=summarize(user,key,period,dimension)
    previous=summarize(user,key,period.previous(),dimension)
    a,b=current["value"],previous["value"]
    # Never silently present a comparison of stale or incomplete values.
    valid=current["status"]==previous["status"]=="measured"
    return {"current":current,"previous":previous,
            "change":a-b if valid and a is not None and b is not None else None,
            "growth_percent":growth_percent(a,b) if valid else None}


def load_bounded_history(user, keys, buckets, currency=None):
    """One authorized bounded snapshot query, with current version/metadata checks."""
    actor = fresh_actor(user)
    contracts = {key: authorize_actor(actor, key) for key in keys}
    if not buckets or len(buckets) > 91:
        raise ValidationError("Invalid snapshot history window.")
    now = timezone.now()
    versions = Q(pk__in=[])
    for key, contract in contracts.items():
        clause = Q(definition__key=key, definition__version=contract.version)
        if contract.unit == "currency":
            clause &= Q(dimension__in=("", currency))
        elif key == "subscription.active_by_plan":
            clause &= Q(period_start=buckets[-1].start)
        else:
            clause &= Q(dimension="")
        versions |= clause
    allowed = {(bucket.start, bucket.end) for bucket in buckets}
    rows = MetricSnapshot.objects.filter(versions, period_start__gte=buckets[0].start,
        period_end__lte=buckets[-1].end, calculated_at__lte=now,
        run__status__in=("succeeded", "partial")).select_related("definition").order_by()
    # Match the requested grain in SQL as well as in the validated projection.
    if len(buckets) == 1:
        rows = rows.filter(period_start=buckets[0].start, period_end=buckets[0].end)
    elif all(b.end-b.start == timedelta(days=1) for b in buckets):
        rows = rows.filter(period_end=F("period_start")+timedelta(days=1))
    result = {}
    for row in rows.iterator(chunk_size=1000):
        contract = contracts[row.definition.key]
        if (row.period_start, row.period_end) not in allowed or any(
                getattr(row.definition, field) != value for field, value in contract.metadata().items()):
            continue
        try:
            reading = Reading(contract.key, row.value, row.dimension, row.status)
            if not _valid_dimension(reading):
                continue
        except (ValidationError, ValueError, TypeError, ArithmeticError):
            continue
        reference = min(now, row.period_end) if contract.kind == "stock" else row.calculated_at
        stale = row.refresh_failed_at is not None or reference-row.calculated_at > timedelta(seconds=contract.freshness_seconds)
        result[contract.key, row.period_start, row.dimension] = {
            "value": row.value, "status": "stale" if stale and row.status == "measured" else row.status,
            "calculated_at": row.calculated_at, "run_id": row.run_id}
    return result


def load_financial_history(user, keys, buckets, currency):
    """Preserve existing financial history call contract."""
    return load_bounded_history(user, keys, buckets, currency)


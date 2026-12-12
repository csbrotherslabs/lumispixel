"""Snapshot-only history; daily cohorts are disjoint, stocks are never summed."""
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.utils import timezone
from .intelligence_contracts import Period, authorize, require_elapsed_period, growth_percent
from .intelligence_snapshots import read_snapshot, _current_day
from .intelligence_reconciliation import WEIGHTED


def days(period, maximum=90):
    require_elapsed_period(period)
    if (period.start != _current_day(period.start).start or
            period.end != _current_day(period.end).start or
            period.end-period.start > timedelta(days=maximum)):
        raise ValidationError("Use complete UTC days within the supported range.")
    return tuple(Period(period.start+timedelta(days=i),period.start+timedelta(days=i+1))
                 for i in range((period.end-period.start).days))


def _scalar(rows, dimension):
    matched=[r for r in rows if r["dimension"]==dimension]
    if len(matched)!=1 or matched[0]["value"] is None:
        return None
    return matched[0]


def _point(user,key,bucket,dimension):
    row=_scalar(read_snapshot(user,key,bucket),dimension)
    return {"start":bucket.start,"end":bucket.end,"value":row["value"] if row else None,
            "status":row["status"] if row else "unavailable",
            "calculated_at":row["calculated_at"] if row else None}


def trend(user,key,period,dimension=""):
    authorize(user,key)
    return tuple(_point(user,key,b,dimension) for b in days(period))


def summarize(user,key,period,dimension=""):
    contract=authorize(user,key)
    buckets=days(period)
    if contract.kind=="stock":
        point=_point(user,key,buckets[-1],dimension)
        return {**point,"coverage":int(point["value"] is not None),"expected":1,
                "method":"last_day_observation"}
    # Currency rows with absent currency are not presumed zero. Exact-period
    # capture remains available for periods where daily currency coverage fails.
    if key in WEIGHTED:
        num,den,scale=WEIGHTED[key]
        authorize(user,num)
        authorize(user,den)
        pairs=[]
        for bucket in buckets:
            n=_scalar(read_snapshot(user,num,bucket),dimension)
            d=_scalar(read_snapshot(user,den,bucket),dimension)
            # The component rows must come from the same successful capture.
            if n and d and n["run_id"]==d["run_id"]:
                pairs.append((n,d))
        coverage=len(pairs)
        if coverage!=len(buckets):
            return {"value":None,"status":"unavailable","coverage":coverage,"expected":len(buckets),"method":"weighted"}
        total=sum(n["value"] for n,d in pairs)
        count=sum(d["value"] for n,d in pairs)
        value=(Decimal(total)*scale/count).quantize(Decimal("0.000001")) if count else None
        stale=any(r["status"]=="stale" for pair in pairs for r in pair)
        return {"value":value,"status":("stale" if stale else "measured") if value is not None else "unavailable",
                "coverage":coverage,"expected":len(buckets),"method":"weighted"}
    if contract.unit not in ("count","currency","seconds","bytes"):
        return {"value":None,"status":"unavailable","coverage":0,"expected":len(buckets),"method":"unsupported"}
    points=trend(user,key,period,dimension)
    known=[p for p in points if p["value"] is not None]
    complete=len(known)==len(buckets)
    value=sum(p["value"] for p in known) if complete else None
    return {"value":value,"status":("stale" if any(p["status"]=="stale" for p in known) else "measured") if complete else "unavailable",
            "coverage":len(known),"expected":len(buckets),"method":"sum_disjoint_days"}


def compare(user,key,period,dimension=""):
    current=summarize(user,key,period,dimension)
    previous=summarize(user,key,period.previous(),dimension)
    a,b=current["value"],previous["value"]
    # Never silently present a comparison of stale or incomplete values.
    valid=current["status"]==previous["status"]=="measured"
    return {"current":current,"previous":previous,
            "change":a-b if valid and a is not None and b is not None else None,
            "growth_percent":growth_percent(a,b) if valid else None}

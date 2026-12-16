"""IW12 snapshot-only history for the future Automation and Email workspaces."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone

from .intelligence_contracts import REGISTRY, Period
from .intelligence_history import load_bounded_history, _point
from .intelligence_reconciliation import WEIGHTED
from .intelligence_snapshots import _current_day

PERIODS = (7, 30, 90)


def _weighted(rows, key, buckets):
    num, den, scale = WEIGHTED[key]
    pairs = []
    for bucket in buckets:
        n = rows.get((num, bucket.start, ""))
        d = rows.get((den, bucket.start, ""))
        if (not n or not d or n["value"] is None or d["value"] is None
                or n["run_id"] != d["run_id"] or (not d["value"] and n["value"])
                or (scale == 100 and n["value"] > d["value"])):
            continue
        pairs.append((n, d))
    denominator = sum(d["value"] for _, d in pairs)
    complete = len(pairs) == len(buckets)
    value = (sum(n["value"] for n, _ in pairs)*Decimal(scale)/denominator).quantize(
        Decimal("0.000001")) if complete and denominator else None
    return {"value": value, "coverage": len(pairs), "expected": len(buckets),
        "calculated_at": min((r["calculated_at"] for pair in pairs for r in pair), default=None),
        "status": ("stale" if any(r["status"] == "stale" for pair in pairs for r in pair) else "measured")
                  if value is not None else "unavailable"}


def history(user, domain, days=7):
    if domain not in ("automation", "email") or type(days) is not int or days not in PERIODS:
        raise ValidationError("Unsupported operational history window.")
    today = _current_day(timezone.now())
    closed = tuple(Period(today.start-timedelta(days=offset),
        today.start-timedelta(days=offset-1)) for offset in range(days, 0, -1))
    keys = tuple(key for key in REGISTRY if key.startswith(domain + "."))
    # Every key is reauthorized by the loader, including weighted components.
    rows = load_bounded_history(user, keys, (*closed, today))
    metrics = {}
    for key in keys:
        contract = REGISTRY[key]
        series = [_point(rows, key, bucket, "") for bucket in closed]
        if contract.kind == "stock":
            summary = _point(rows, key, today, "")
        elif key in WEIGHTED:
            summary = _weighted(rows, key, closed)
            # Daily ratios are also governed by valid, same-run components.
            for i, bucket in enumerate(closed):
                result = _weighted(rows, key, (bucket,))
                series[i].update(value=result["value"], status=result["status"], calculated_at=result["calculated_at"])
        else:
            known = [point for point in series if point["value"] is not None]
            complete = len(known) == len(closed)
            summary = {"value": sum(p["value"] for p in known) if complete else None,
                "status": ("stale" if any(p["status"] == "stale" for p in known) else "measured")
                          if complete else "unavailable",
                "coverage": len(known), "expected": len(closed)}
        metrics[key] = {"label": contract.label, "unit": contract.unit, "kind": contract.kind,
            "description": contract.description, "summary": summary, "series": series}
    return {"domain": domain, "days": days, "start": closed[0].start, "end": today.start, "metrics": metrics}

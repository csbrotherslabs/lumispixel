"""Read-only presentation of already authorized daily AI history observations."""
from decimal import Decimal, ROUND_CEILING

METRICS = (
    ("starts", "Attempts started"),
    ("ends", "Attempts ended"),
    ("failures", "Failed attempts"),
    ("settled", "Credits consumed"),
    ("reversed", "Credits reversed"),
)


def _measured(point):
    return point["status"] == "measured" and point["value"] is not None


def _metric(series, spec):
    key, label = spec
    points = series["points"]
    measured = [p["value"] for p in points if _measured(p)]
    total = sum(measured, Decimal(0)) if measured else None
    return {
        "key": key, "label": label, "points": points,
        "total": f"{total:,.0f}" if total is not None else "—",
        "coverage": len(measured), "expected": len(points),
        "stale": sum(p["status"] == "stale" for p in points),
        "missing": sum(not _measured(p) and p["status"] != "stale" for p in points),
    }


def _chart(metrics, title, unit):
    # One shared scale per unit. A zero-only chart has a nonzero integer axis;
    # unavailable/stale observations are never plotted or bridged.
    maximum = max((p["value"] for m in metrics for p in m["points"] if _measured(p)), default=Decimal(0))
    step = max(1, int((Decimal(maximum) / 4).to_integral_value(rounding=ROUND_CEILING)))
    magnitude = 10 ** (len(str(step)) - 1)
    step = next((n * magnitude for n in (1, 2, 5, 10) if n * magnitude >= step))
    ceiling = step * 4
    n = metrics[0]["expected"]
    traces = []
    for metric in metrics:
        segments, dots = [], []
        current = []
        for i, point in enumerate(metric["points"]):
            if _measured(point):
                x = 600 * i / max(n - 1, 1)
                y = 144 - 144 * float(Decimal(point["value"]) / ceiling)
                current.append(f"{x:.2f},{y:.2f}")
                # A tiny round stroke also shows an isolated measured zero.
                dots.append(f"M{x:.2f},{y:.2f}h0.01")
            elif current:
                segments.append("M" + " L".join(current))
                current = []
        if current:
            segments.append("M" + " L".join(current))
        traces.append({"key": metric["key"], "line": " ".join(segments), "dots": " ".join(dots)})
    return {
        "title": title, "unit": unit, "metrics": metrics, "traces": traces,
        "measured": any(m["coverage"] for m in metrics),
        "ticks": [f"{step * i:,}" for i in range(4, -1, -1)],
        "dates": [metrics[0]["points"][i]["day"] for i in (0, (n - 1) // 2, n - 1)],
    }


def ai_history_dashboard(series):
    metrics = [_metric(s, spec) for s, spec in zip(series, METRICS)]
    rows = [{"day": points[0]["day"], "cells": [
        {**p, "measured": _measured(p)} for p in points
    ]} for points in zip(*(m["points"] for m in metrics))]
    return {
        "summary": [metrics[i] for i in (0, 1, 3, 4)],
        "metrics": metrics,
        "charts": [
            _chart(metrics[:3], "Processing performance", "Attempts"),
            _chart(metrics[3:], "AI credit activity", "Credits"),
        ],
        "rows": list(reversed(rows)),
        "start": rows[0]["day"], "end": rows[-1]["day"],
        "expected": len(rows),
    }

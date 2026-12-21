"""Presentation projections only; no new reads or financial calculations."""
from decimal import Decimal


def history_presentation(report):
    """Draw independent, gap-preserving series from authorized measured cells."""
    days = list(reversed(report["daily"]))
    charts = []
    for index, label in enumerate(report["headers"]):
        observed = [(i, day["cells"][index]) for i, day in enumerate(days)
                    if day["cells"][index]["status"] == "measured"
                    and day["cells"][index]["value"] is not None]
        if not observed:
            continue
        low = min(Decimal(cell["value"]) for _, cell in observed)
        high = max(Decimal(cell["value"]) for _, cell in observed)
        # Independent scales; values remain available in the evidence table.
        span = high - low
        points, segments, segment = [], [], []
        previous = -2
        for i, cell in observed:
            x = 12 + 296 * i / max(1, len(days) - 1)
            y = 58 if not span else 104 - 92 * float((Decimal(cell["value"]) - low) / span)
            point = {"x": f"{x:.2f}", "y": f"{y:.2f}", "date": days[i]["date"],
                     "display": cell["display"]}
            if i != previous + 1 and segment:
                segments.append(" ".join(segment))
                segment = []
            segment.append(f'{point["x"]},{point["y"]}')
            points.append(point)
            previous = i
        if segment:
            segments.append(" ".join(segment))
        charts.append({"label": label, "points": points, "segments": segments,
                       "coverage": len(points), "expected": len(days),
                       "latest": points[-1]["display"], "latest_date": points[-1]["date"],
                       "minimum": next(cell["display"] for _, cell in observed if Decimal(cell["value"]) == low),
                       "maximum": next(cell["display"] for _, cell in observed if Decimal(cell["value"]) == high)})
    return {"current_available": [item for item in report["current"] if item["value"] is not None],
            "current_unavailable": [item for item in report["current"] if item["value"] is None],
            "summary_available": [item for item in report["summaries"] if item["value"] is not None],
            "summary_unavailable": [item for item in report["summaries"] if item["value"] is None],
            "charts": charts,
            "has_daily_values": any(cell["value"] is not None for day in days for cell in day["cells"])}

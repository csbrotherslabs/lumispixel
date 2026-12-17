from datetime import timedelta
from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

def reconciliation_health(backlog, now=None):
    now = now or timezone.now()
    heartbeat = cache.get_many(("email:reconcile:last_finished", "email:reconcile:last_result"))
    finished = heartbeat.get("email:reconcile:last_finished")
    stamp = parse_datetime(finished) if isinstance(finished, str) else None
    result = heartbeat.get("email:reconcile:last_result")
    if not stamp or timezone.is_naive(stamp):
        state = "Unknown"
    elif now - stamp > timedelta(minutes=5):
        state = "Stale"
    elif result == "completed":
        state = "Healthy"
    else:
        state = "Degraded"
    alerts = []
    if state != "Healthy":
        alerts.append("Reconciliation heartbeat: " + state)
    for key, label in (("uncertain", "Uncertain deliveries"), ("dead", "Terminal failures"), ("overdue", "Overdue queued deliveries")):
        if backlog.get(key):
            alerts.append(f"{label}: {backlog[key]}")
    return {"state": state, "last_finished": stamp, "alerts": alerts}


def persisted_reconciliation_health(backlog, now=None):
    """Worker-written database evidence; cache-era heartbeats are not migrated."""
    from .reconciliation_health import latest
    result = latest("email", now)
    alerts = []
    if result["state"] != "Healthy":
        alerts.append("Reconciliation heartbeat: " + result["state"])
    for key, label in (("uncertain", "Uncertain deliveries"), ("dead", "Terminal failures"), ("overdue", "Overdue queued deliveries")):
        if backlog.get(key):
            alerts.append(f"{label}: {backlog[key]}")
    return {**result, "alerts": alerts}

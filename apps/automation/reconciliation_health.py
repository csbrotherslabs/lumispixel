"""Durable completion outcomes for existing reconciliation tasks.

A newer started run takes precedence over an older slow worker. The record
contains no exceptions, identifiers, provider requests or task arguments.
"""
import logging
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import OperationalReconciliationState

logger = logging.getLogger(__name__)
FRESHNESS = {"exceptions": timedelta(minutes=15), "email": timedelta(minutes=5)}


@transaction.atomic
def record(key, started_at, outcome):
    finished_at = timezone.now()
    if (key not in FRESHNESS or outcome not in ("completed", "degraded", "failed")
            or timezone.is_naive(started_at) or started_at > finished_at):
        raise ValueError("Invalid reconciliation evidence")
    row, created = OperationalReconciliationState.objects.select_for_update().get_or_create(
        key=key, defaults={"started_at": started_at, "finished_at": finished_at, "outcome": outcome})
    if not created and started_at > row.started_at:
        row.started_at, row.finished_at, row.outcome = started_at, finished_at, outcome
        row.save(update_fields=["started_at", "finished_at", "outcome"])


def record_failure(key, started_at):
    # Do not mask the task's original exception if the database is unavailable.
    try:
        record(key, started_at, "failed")
    except Exception:
        logger.error("Could not persist reconciliation failure")


def latest(key, now=None):
    if key not in FRESHNESS:
        raise ValueError("Unknown reconciliation source")
    now = now or timezone.now()
    row = OperationalReconciliationState.objects.filter(pk=key).first()
    if not row or not row.started_at <= row.finished_at <= now:
        return {"state": "Unknown", "last_finished": None}
    if now-row.finished_at >= FRESHNESS[key]:
        state = "Stale"
    else:
        state = {"completed": "Healthy", "degraded": "Degraded", "failed": "Failed"}.get(row.outcome, "Unknown")
    return {"state": state, "last_finished": row.finished_at}

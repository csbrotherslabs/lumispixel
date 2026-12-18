"""Read-only IW11/IW12 history and current IW11/IW13 evidence.

Mutable case scope is never persisted, queued or exported by this adapter.
"""
from dataclasses import dataclass
from datetime import datetime, timezone as utc

from django.core.exceptions import PermissionDenied
from django.utils import timezone

from ..access import Capability, has_capability
from .business import BusinessReport, _history_preview, default_period
from .permissions import authorize_report
from .periods import window


@dataclass(frozen=True)
class CurrentMetric:
    key: str
    label: str
    value: int | str | None
    status: str
    observed_at: datetime | None
    source: str
    basis: str
    source_version: int | None = None


@dataclass(frozen=True)
class OperationalReport(BusinessReport):
    current_evidence: tuple[CurrentMetric, ...] = ()
    scope: str = "authorized aggregate snapshots"


# Fixed source keys, never requested by user input.
_WORKERS = (
    ("responding_workers", "Responding workers", "platform.worker_responses",
     "Observed worker replies, not a fleet inventory."),
    ("ready_messages", "Reported ready messages", "platform.queue_backlog",
     "Ready message counts from reported configured queues; excludes scheduled and reserved work."),
    ("dispatcher", "Dispatcher heartbeat", "platform.scheduler",
     "Last dispatcher task execution; not Beat process health."),
    ("queue_age", "Oldest ready message age", "platform.queue_age",
     "No trustworthy enqueue timestamp without broker instrumentation."),
)
_CASES = {"TS01": "security", "TS02": "safety", "TS03": "privacy", "TS04": "compliance"}
_CASE_STATS = (
    ("active", "Active cases"), ("unassigned", "Active unassigned cases"),
    ("closed", "Closed cases"), ("attention", "Cases requiring attention"),
)
_RETENTION_STATS = (("retention_reviews", "Active retention reviews"),
                    ("recorded_hold_flags", "Recorded retention hold flags"))
_APPROVAL_STATS = (
    ("pending", "Pending review"), ("approved", "Approved review"),
    ("rejected", "Rejected review"), ("cancelled", "Cancelled review"),
)


def _latest_window(period):
    now = timezone.now().astimezone(utc.utc)
    return period.end == now.replace(hour=0, minute=0, second=0, microsecond=0)


def _worker_evidence(actor, period):
    from ..monitoring_engine import latest_checks
    from ..system_presentation import worker_summary
    checks = latest_checks(actor, getattr(actor, "employee_profile", None)) if _latest_window(period) else []
    by_key = {c["key"]: c for c in checks}
    summary = worker_summary(checks)
    values = dict(zip((k for k, _, _, _ in _WORKERS), (summary[0]["value"], summary[1]["value"],
                                                      summary[2]["value"], None)))
    result = []
    for key, label, source, basis in _WORKERS:
        evidence = by_key.get(source, {})
        state = evidence.get("status")
        value = values[key]
        measured = state in ("observed", "healthy", "degraded", "unhealthy") and (
            (key == "dispatcher" and isinstance(value, str)) or (type(value) is int and value >= 0))
        # The canonical source withholds metric values for stale observations.
        # Preserve the stale state but don't resurrect its raw measurements.
        status = "measured" if measured else "stale" if state == "stale" else "unavailable"
        result.append(CurrentMetric(key, label, value if measured else None, status,
            evidence.get("observed_at") if status != "unavailable" else None, source, basis,
            evidence.get("version") if status != "unavailable" else None))
    return tuple(result)


def _case_evidence(actor, key, period):
    from django.db.models import Count, Q
    from ..iw13_access import (case_stats, domain_for, scoped_records,
                              _visible_remediation_approvals_for_current)
    latest = _latest_window(period)
    values = {}
    observed = None
    if key == "TS05":
        stats = _APPROVAL_STATS
        scope = ("Authorized remediation review register" if has_capability(actor, Capability.IW13_REMEDIATION_REVIEW)
                 else "Own bound requests for currently assigned cases")
        basis = "Current bound approval state; approval is not remediation execution."
        source = "IW13 visible remediation approvals"
        if latest:
            values = _visible_remediation_approvals_for_current(actor).aggregate(
                **{status: Count("pk", filter=Q(status=status)) for status, _ in stats})
    else:
        name = _CASES[key]
        stats = _CASE_STATS + (_RETENTION_STATS if name == "compliance" else ())
        scope = "All authorized cases" if actor.is_superuser else "Currently assigned cases only"
        source = "IW13 scoped case register: " + name
        basis = ("Current case state; attention means active cases past their configured due time."
                 if name in ("privacy", "compliance")
                 else "Current case state; attention means active high or critical severity cases.")
        if name == "compliance":
            basis += " Hold flags count visible retention records only, not effective class-wide holds or disposal authorization."
        if latest:
            values = case_stats(scoped_records(actor, domain_for(name)), name, include_retention=name == "compliance")
    if latest:
        observed = timezone.now()
    return tuple(CurrentMetric(name, label, values.get(name),
                  "measured" if name in values else "unavailable", observed if name in values else None,
                  source, basis, 1 if name in values else None) for name, label in stats), scope


def _scope_signature(actor):
    """Reject an identity/scope change during a current preview, even if read survives."""
    return (actor.is_superuser, getattr(getattr(actor, "employee_profile", None), "pk", None),
            has_capability(actor, Capability.IW13_REMEDIATION_REVIEW),
            has_capability(actor, Capability.IW13_REMEDIATION_REQUEST))


def preview(actor, report_key, period=None):
    current, definition = authorize_report(actor, report_key)
    if definition.domain not in ("operations", "governance"):
        raise PermissionDenied
    period = default_period(report_key) if period is None else window(period)
    if definition.adapter == "history":
        result, _, _ = _history_preview(current, definition, period)
        return result
    if definition.adapter == "worker_evidence":
        evidence = _worker_evidence(current, period)
        scope = "Latest authorized platform monitoring evidence"
    elif definition.adapter == "governance":
        evidence, scope = _case_evidence(current, report_key, period)
    else:
        raise PermissionDenied
    refreshed, _ = authorize_report(current, report_key)
    if _scope_signature(current) != _scope_signature(refreshed):
        raise PermissionDenied
    return OperationalReport(definition, period, None, (), current_evidence=evidence, scope=scope)

"""Executive and growth report read models, composed from authorized snapshots.

No live fact scans, document creation, schedule registration or provider calls.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from ..intelligence_contracts import Period, REGISTRY, growth_percent
from ..intelligence_history import reduce_loaded_history
from ..intelligence_reconciliation import WEIGHTED
from ..iw14_contracts import EXACT_WINDOW_KEYS
from ..iw14_privacy import COHORT_FAMILY, COHORT_MINIMUM, cohort_summary
from .permissions import authorize_report
from .periods import comparison, window
from .projections import _read_history
from .registry import ReportDefinition, UNVERIFIED_PLATFORM_METRICS, UNVERIFIED_OPERATIONAL_METRICS


@dataclass(frozen=True)
class Observation:
    value: Decimal | int | None
    status: str
    method: str
    coverage: int | None
    expected: int | None
    observed_at: datetime | None
    run_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class TrendPoint:
    start: datetime
    end: datetime
    observation: Observation


@dataclass(frozen=True)
class ReportMetric:
    key: str
    label: str
    definition: str
    source: str
    metric_version: int
    unit: str
    kind: str
    current: Observation
    previous: Observation
    absolute_change: Decimal | int | None
    relative_change_percent: Decimal | None
    trend: tuple[TrendPoint, ...]
    currency: str = ""


@dataclass(frozen=True)
class SegmentMetric:
    key: str
    label: str
    definition: str
    value: int | None
    status: str


@dataclass(frozen=True)
class SegmentObservation:
    source: str
    source_version: int
    status: str
    observed_at: datetime | None
    metrics: tuple[SegmentMetric, ...]
    # Current IW6 snapshot has no historical versions or comparison.
    basis: str = "Latest current observation, not historical segment membership."


@dataclass(frozen=True)
class BusinessReport:
    definition: ReportDefinition
    period: Period
    previous_period: Period | None
    metrics: tuple[ReportMetric, ...]
    segments: SegmentObservation | None = None


def default_period(report_key, *, now=None):
    """Calendar-review presets; comparisons always use equal adjacent windows."""
    today = (now or timezone.now()).astimezone(utc.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if report_key == "EX02":
        end = today.replace(day=1)
        start = (end - timedelta(days=1)).replace(day=1)
    elif report_key == "EX03":
        end = today.replace(month=3*((today.month-1)//3)+1, day=1)
        last = end - timedelta(days=1)
        start = last.replace(month=3*((last.month-1)//3)+1, day=1)
    else:
        end = today
        start = end - timedelta(days=30)
    return window(Period(start, end))


def _observation(summary, used):
    value = summary["value"]
    return Observation(value, summary["status"], summary["method"], summary["coverage"],
                       summary["expected"], min((r["calculated_at"] for r in used), default=None)
                       if value is not None else None,
                       tuple(sorted({r["run_id"] for r in used if r["run_id"] is not None}))
                       if value is not None else ())


def _exact(key, period, rows, *, method, dimension=""):
    row = rows.get((key, period.start, dimension))
    valid = bool(row and row["value"] is not None and row["run_id"] is not None)
    return Observation(row["value"] if valid else None, row["status"] if valid else "unavailable",
                       method, int(valid), 1, row["calculated_at"] if valid else None,
                       (row["run_id"],) if valid else ())


def _summary(key, period, buckets, daily, exact, currency=""):
    if key in UNVERIFIED_PLATFORM_METRICS or key in UNVERIFIED_OPERATIONAL_METRICS:
        return Observation(None, "unavailable", "unverified_provider_evidence" if key in UNVERIFIED_PLATFORM_METRICS else "unverified_sla_evidence", None, None, None)
    if key in COHORT_FAMILY:
        value, status, _, _, observed = cohort_summary(key, daily, exact, [b.start for b in buckets])
        # Linked-component coverage and capture IDs never leave the gate.
        return Observation(value, status, "protected_cohort", None, None, observed if value is not None else None)
    contract = REGISTRY[key]
    dimension = currency if contract.unit == "currency" else ""
    if key in EXACT_WINDOW_KEYS:
        return _exact(key, period, exact, method="exact_window_distinct", dimension=dimension)
    if contract.kind == "flow" and contract.unit == "percent" and key not in WEIGHTED:
        return _exact(key, period, exact, method="exact_window_ratio", dimension=dimension)
    summary, used = reduce_loaded_history(key, buckets, daily, dimension)
    return _observation(summary, used)


def _series(key, buckets, daily, currency=""):
    if key in COHORT_FAMILY:
        # Avoid daily disclosure of linked counts via charts or drilldowns.
        return ()
    return tuple(TrendPoint(bucket.start, bucket.end,
        _summary(key, bucket, (bucket,), daily, daily, currency)) for bucket in buckets)


def _metric(key, current, previous, trend, currency=""):
    c = REGISTRY[key]
    valid = current.status == previous.status == "measured" and current.value is not None and previous.value is not None
    return ReportMetric(key, c.label, c.description, c.source, c.version, c.unit, c.kind,
                        current, previous, current.value-previous.value if valid else None,
                        growth_percent(current.value, previous.value) if valid else None, trend,
                        currency if c.unit == "currency" else "")


# Fixed safe IW6 presentation subset, no account-level rows or security fields.
SEGMENT_KEYS = ("new_30d", "onboarding_7d", "client_only", "photographer_only",
                "dual_profile", "membership_only")


def _segments(actor, report, period):
    # IW6's singleton snapshot is not an archival history. Read only for a
    # latest-window request, and label it as a separate current observation.
    from ..customer_segments import SEGMENTS, VERSION, segment_report
    source = "IW6 CustomerSegmentSnapshot"
    today = timezone.now().astimezone(utc.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    status, observed, values = "unavailable", None, {}
    if period.end == today:
        snapshot = segment_report(actor)
        projected = {card["key"]: card["value"] for card in snapshot["segments"] if card["key"] in SEGMENT_KEYS}
        if set(projected) != set(SEGMENT_KEYS):
            raise PermissionDenied
        if snapshot["status"] in ("measured", "stale"):
            values = projected
            status, observed = snapshot["status"], snapshot["calculated_at"]
            # Do not release the related partition/overlapping counts if any
            # positive small segment or overall small population is present.
            # A verified zero in a sufficiently large otherwise-safe cohort
            # is a measured zero, not missing data.
            if (snapshot["population"] < COHORT_MINIMUM
                    or any(0 < value < COHORT_MINIMUM for value in values.values())):
                status, observed, values = "suppressed", None, {}
    authorize_report(actor, report.key)
    cards = tuple(SegmentMetric(key, SEGMENTS[key][1], SEGMENTS[key][2],
                                values.get(key), status) for key in SEGMENT_KEYS)
    return SegmentObservation(source, VERSION, status, observed, cards)


def preview(actor, report_key, period=None):
    """Authorize and build a complete report projection without persistence.

    Every report definition is fixed by code, and only Batch B domains have
    this read facade. All snapshots are per-observation evidence, not a single
    transactional freeze; generation will pin a validated report version.
    """
    current_actor, report = authorize_report(actor, report_key)
    if report.domain not in ("executive", "growth"):
        raise PermissionDenied
    period = default_period(report_key) if period is None else window(period)
    if report.adapter == "customer_segments":
        return BusinessReport(report, period, None, (), _segments(current_actor, report, period))
    result, _, _ = _history_preview(current_actor, report, period)
    return result


def _history_preview(actor, report, period, *, currency="", exclude=()):
    """Shared trusted projection; returns private loaded windows to domain adapters.

    Do not return the raw windows to the UI, export or a request handler.
    """
    previous_period = comparison(period)
    current = _read_history(actor, report.key, period, currency=currency)
    prior = _read_history(actor, report.key, previous_period, currency=currency)
    _, buckets, daily, exact = current
    _, prior_buckets, prior_daily, prior_exact = prior
    metrics = tuple(_metric(key, _summary(key, period, buckets, daily, exact, currency),
                            _summary(key, previous_period, prior_buckets, prior_daily, prior_exact, currency),
                            _series(key, buckets, daily, currency), currency)
                    for key in report.metrics if key not in exclude)
    authorize_report(actor, report.key)
    return BusinessReport(report, period, previous_period, metrics), current, prior

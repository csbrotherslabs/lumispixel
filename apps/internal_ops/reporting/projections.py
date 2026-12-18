"""Bounded authorized evidence adapter, not a new metric calculation engine.

Batch A returns daily evidence and exact-window evidence separately. Only the
existing cohort gate may release linked cohort results. No rendering caller yet.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from ..intelligence_contracts import REGISTRY
from ..intelligence_history import load_bounded_history
from ..iw14_privacy import COHORT_FAMILY, cohort_summary
from .permissions import authorize_report
from .periods import bucket_chunks, window
from .registry import UNVERIFIED_PLATFORM_METRICS, UNVERIFIED_OPERATIONAL_METRICS

@dataclass(frozen=True)
class Evidence:
    key: str
    metric_version: int
    source: str
    unit: str
    kind: str
    start: datetime
    end: datetime
    value: Decimal | None
    status: str
    observed_at: datetime | None
    run_id: int | None
    currency: str

    def __post_init__(self):
        if self.status not in ("measured", "stale", "unavailable", "suppressed"):
            raise ValidationError("Invalid reporting evidence state.")
        if (self.status in ("unavailable", "suppressed")) != (self.value is None):
            raise ValidationError("Invalid reporting evidence value.")
        if self.value is None and (self.observed_at is not None or self.run_id is not None):
            raise ValidationError("Unavailable evidence cannot disclose lineage.")

def _point(key, period, rows, currency):
    contract = REGISTRY[key]
    dimension = currency if contract.unit == "currency" else ""
    row = rows.get((key, period.start, dimension))
    value = row["value"] if row and key not in UNVERIFIED_PLATFORM_METRICS and key not in UNVERIFIED_OPERATIONAL_METRICS else None
    return Evidence(key, contract.version, contract.source, contract.unit, contract.kind,
                    period.start, period.end, value,
                    row["status"] if value is not None else "unavailable",
                    row["calculated_at"] if value is not None else None,
                    row["run_id"] if value is not None else None, dimension)

def _read_history(actor, report_key, period, *, currency=""):
    current, report = authorize_report(actor, report_key)
    period = window(period)
    if report.adapter != "history":
        raise ValidationError("Report requires a specialized source adapter.")
    monetary = report.currency_required
    if not isinstance(currency, str) or (currency not in SUPPORTED_CURRENCIES if monetary else currency != ""):
        raise ValidationError("Invalid reporting currency.")
    chunks = bucket_chunks(period)
    buckets = tuple(b for chunk in chunks for b in chunk)
    daily = {}
    for chunk in chunks:
        daily.update(load_bounded_history(current, report.dependencies, chunk, currency or None))
    flow_keys = tuple(key for key in report.dependencies if REGISTRY[key].kind == "flow")
    exact = load_bounded_history(current, flow_keys, (period,), currency or None) if flow_keys else {}
    # Freshly validate report permissions again after all source reads.
    authorize_report(current, report_key)
    return report, buckets, daily, exact


def evidence(actor, report_key, period, *, currency=""):
    report, buckets, daily, exact = _read_history(actor, report_key, period, currency=currency)
    points, whole = [], []
    for key in report.metrics:
        contract = REGISTRY[key]
        if key in COHORT_FAMILY:
            value, status, _, _, observed = cohort_summary(key, daily, exact, [b.start for b in buckets])
            # No raw numerator/denominator, daily cohort points, suppressed coverage
            # or capture IDs escape this adapter as ancillary evidence.
            whole.append(Evidence(key, contract.version, contract.source, contract.unit,
                contract.kind, period.start, period.end, value, status,
                observed if value is not None else None, None, ""))
            continue
        points.extend(_point(key, b, daily, currency) for b in buckets)
        if contract.kind == "flow":
            whole.append(_point(key, period, exact, currency))
    return {"definition": report, "daily": tuple(points), "exact": tuple(whole)}

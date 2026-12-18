"""Authorized financial and infrastructure report projections, no mutations."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone as utc
from decimal import Decimal
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from ..intelligence_contracts import Period, growth_percent
from ..intelligence_history import reduce_additive_rows
from .business import (BusinessReport, Observation, ReportMetric, TrendPoint,
                       _history_preview, _observation, default_period)
from .permissions import authorize_report
from .periods import window


@dataclass(frozen=True)
class PlanCount:
    plan_id: int
    label: str
    value: Decimal


@dataclass(frozen=True)
class PlanDistribution:
    status: str
    observed_at: datetime | None
    run_id: int | None
    counts: tuple[PlanCount, ...]
    source: str = "subscription.active_by_plan v1; current plan names"


@dataclass(frozen=True)
class MonthlyCost:
    month: date
    currency: str
    provenance: str
    value: Decimal | None
    pool_count: int | None
    imported_at: datetime | None
    status: str
    source: str = "IW10 reviewed cost pools; not complete expense or payment evidence"


@dataclass(frozen=True)
class InventoryObservation:
    status: str
    observed_at: datetime | None = None
    current_bytes: int | None = None
    retained_bytes: int | None = None
    observed_bytes: int | None = None
    original_size_mismatches: int | None = None
    original_candidates: int | None = None
    original_unresolved: int | None = None
    basis: str = "Latest complete gallery-prefix version listing; not quota or historical stock."


@dataclass(frozen=True)
class FinancialResourceReport(BusinessReport):
    currency: str = ""
    plan_current: PlanDistribution | None = None
    plan_previous: PlanDistribution | None = None
    costs: tuple[MonthlyCost, ...] = ()
    previous_costs: tuple[MonthlyCost, ...] = ()
    inventory: InventoryObservation | None = None
    cost_evidence_status: str | None = None
    previous_cost_evidence_status: str | None = None
    cost_basis: str = "Complete calendar months within each equal-length report window; provenance shown separately."


def _net_cash(buckets, rows, currency):
    from ..financial_history import net_cash_point
    points = tuple(net_cash_point(rows.get(("finance.gross_payments", b.start, currency)),
                                 rows.get(("finance.refund_volume", b.start, currency)))
                   for b in buckets)
    summary, used = reduce_additive_rows(points, len(buckets))
    trend = tuple(TrendPoint(b.start, b.end, _observation(*reduce_additive_rows((point,), 1)))
                  for b, point in zip(buckets, points))
    return _observation(summary, used), trend


def _net_metric(current, previous, currency):
    a, trend = _net_cash(current[1], current[2], currency)
    b, _ = _net_cash(previous[1], previous[2], currency)
    comparable = a.status == b.status == "measured" and a.value is not None and b.value is not None
    # A negative prior makes relative growth misleading; signed absolute change
    # remains valid. Net cash is not profit, collected platform revenue or credit.
    return ReportMetric("finance.net_recorded_cash", "Net recorded photographer cash",
                        "Recorded completed payments less recorded refunds from paired daily observations; not profit or platform collections.",
                        "IW9 financial_history.net_cash_point", 1, "currency", "flow", a, b,
                        a.value-b.value if comparable else None,
                        growth_percent(a.value,b.value) if comparable and b.value > 0 else None, trend, currency)


def _plan_slice(data):
    """Require the canonical total and full dimension set from the same run."""
    from apps.billing.models import Plan
    _, buckets, daily, _ = data
    start = buckets[-1].start
    total = daily.get(("subscription.active", start, ""))
    rows = [(dimension, row) for (key, day, dimension), row in daily.items()
            if key == "subscription.active_by_plan" and day == start]
    unavailable = PlanDistribution("unavailable", None, None, ())
    if (not total or total["value"] is None or total["run_id"] is None
            or not rows or len(rows) > 100
            or any(r["value"] is None or r["run_id"] != total["run_id"] for _, r in rows)
            or sum(r["value"] for _, r in rows) != total["value"]):
        return unavailable
    if any(not dim for dim, _ in rows):
        if len(rows) != 1 or total["value"] != 0:
            return unavailable
        counts = ()
    else:
        # The canonical loader validates dimension format and integral counts.
        values = {int(dim.split(":")[1]): r["value"] for dim, r in rows}
        names = dict(Plan.objects.filter(pk__in=values).values_list("pk", "name"))
        counts = tuple(PlanCount(pk, names.get(pk, f"Plan {pk}"), value)
                       for pk, value in sorted(values.items()))
    status = "stale" if total["status"] == "stale" or any(r["status"] == "stale" for _,r in rows) else "measured"
    return PlanDistribution(status, min([total["calculated_at"], *(r["calculated_at"] for _,r in rows)]),
                            total["run_id"], counts)


def _next_month(day):
    return (day.replace(day=28)+timedelta(days=4)).replace(day=1)


def _complete_months(period):
    start, end = period.start.date(), period.end.date()
    day = start if start.day == 1 else _next_month(start)
    result = []
    while _next_month(day) <= end:
        result.append(day)
        day = _next_month(day)
    return tuple(result)


def _cost_rows(period, prior, currency):
    from ..models import InfrastructureCostRecord
    from ..resource_history import monthly_cost_evidence
    current_months, prior_months = _complete_months(period), _complete_months(prior)
    months = tuple(sorted(set(current_months + prior_months)))
    data = monthly_cost_evidence(InfrastructureCostRecord.objects.filter(currency=currency), months) if months else {}

    def project(selected):
        result = []
        for month in selected:
            for provenance in ("provider_reported", "estimated"):
                row = data.get((month, provenance))
                # No amount is invented for a missing cost pool; reviewed zero
                # is distinct from missing. Provenance is never combined.
                result.append(MonthlyCost(month, currency, provenance,
                    row["total"] if row else None, row["count"] if row else None,
                    row["latest_import"] if row else None, "measured" if row else "unavailable"))
        return tuple(result)
    return project(current_months), project(prior_months)


def _inventory(period):
    from ..storage_inventory import ASSETS, inventory_summary
    today = timezone.now().astimezone(utc.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if period.end != today:
        return InventoryObservation("unavailable")
    try:
        data = inventory_summary()
        # The existing workspace may display partial evidence. Reporting must
        # not turn it into a measured/complete physical inventory or fill holes.
        if (data["status"] != "Complete" or not data.get("pages")
                or not data.get("finished") or data["finished"] > timezone.now()):
            return InventoryObservation("unavailable")
        assets = data["assets"]
        fields = ("current_bytes","retained_bytes","current_count","retained_count")
        if (len(assets) != len(ASSETS)
                or {item.get("label") for item in assets} != {a.replace("_"," ").title() for a in ASSETS}
                or any(type(item.get(k)) is not int or item[k] < 0 for item in assets for k in fields)):
            return InventoryObservation("unavailable")
        values = [data[k] for k in ("current_bytes","retained_bytes","observed_bytes")]
        counts = [data["counts"][k] for k in ("original_size_mismatches","original_candidates","original_unresolved")]
        if (any(type(v) is not int or v < 0 for v in values + counts)
                or values[0]+values[1] != values[2]):
            return InventoryObservation("unavailable")
        return InventoryObservation("stale" if data["stale"] else "measured", data["finished"], *values, *counts)
    except (AttributeError, KeyError, TypeError, ValueError):
        return InventoryObservation("unavailable")


def preview(actor, report_key, period=None, *, currency=""):
    current_actor, definition = authorize_report(actor, report_key)
    if definition.domain not in ("financial", "infrastructure"):
        raise PermissionDenied
    if period is None:
        period = default_period("EX02" if report_key == "IR05" else report_key)
    else:
        period = window(period)
    result, current, prior = _history_preview(current_actor, definition, period, currency=currency,
                                               exclude=("subscription.active_by_plan",))
    supplemental = {}
    metrics = result.metrics
    if report_key == "FN04":
        metrics += (_net_metric(current, prior, currency),)
    if report_key == "FN03":
        supplemental.update(plan_current=_plan_slice(current), plan_previous=_plan_slice(prior))
    if report_key == "IR05":
        costs, previous_costs = _cost_rows(period, result.previous_period, currency)
        supplemental.update(costs=costs, previous_costs=previous_costs,
                            cost_evidence_status="measured" if any(c.value is not None for c in costs) else "unavailable",
                            previous_cost_evidence_status="measured" if any(c.value is not None for c in previous_costs) else "unavailable")
    if report_key == "IR02":
        supplemental["inventory"] = _inventory(period)
    authorize_report(current_actor, report_key)
    return FinancialResourceReport(definition, period, result.previous_period, metrics,
                                   currency=currency, **supplemental)

"""IW5 snapshot foundation. No worker schedule or dashboard wiring until IW5.9/10."""
from datetime import datetime, time, timedelta, timezone as utc_timezone
from decimal import Decimal
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.billing.models import Subscription
from .intelligence_contracts import REGISTRY, Period, Reading, authorize
from .intelligence_customers import _customer_readings, _subscription_readings
from .intelligence_finance import _financial_readings
from .models import MetricDefinition, MetricAggregationRun, MetricSnapshot


@transaction.atomic
def sync_registry():
    """Trusted deployment/worker service. Existing versions are immutable."""
    result = {}
    for key, contract in REGISTRY.items():
        definition, _ = MetricDefinition.objects.get_or_create(
            key=key, version=contract.version, defaults=contract.metadata())
        if any(getattr(definition, field) != value for field, value in contract.metadata().items()):
            raise ValidationError("Metric metadata changed without a version increment.")
        result[key] = definition
    return result


def _valid_dimension(reading):
    if reading.status == "unavailable":
        return reading.dimension == ""
    if REGISTRY[reading.key].unit == "currency":
        return re.fullmatch(r"[A-Z]{3}", reading.dimension) is not None
    if reading.key == "subscription.active_by_plan":
        return re.fullmatch(r"plan:[1-9][0-9]*", reading.dimension) is not None
    if reading.key == "subscription.by_provider_status":
        return reading.dimension in {
            provider + ":" + status for provider in Subscription.Provider.values
            for status in Subscription.Status.values}
    return reading.dimension == ""


def _current_day(now):
    start = datetime.combine(now.astimezone(utc_timezone.utc).date(), time.min, tzinfo=utc_timezone.utc)
    return Period(start, start + timedelta(days=1))


def _publish(run, definitions, readings, period, measured_at):
    """Private transactional writer. Replace a complete metric slice, never append duplicate dimensions."""
    groups = {}
    for reading in readings:
        if not _valid_dimension(reading):
            raise ValidationError("Invalid metric dimension.")
        groups.setdefault(reading.key, []).append(reading)
    stock_period = _current_day(measured_at)
    for key, values in groups.items():
        if len({v.dimension for v in values}) != len(values):
            raise ValidationError("Duplicate metric dimension.")
        if any(v.status == "unavailable" for v in values) and len(values) != 1:
            raise ValidationError("Cannot mix unavailable and measured dimensions.")
        contract = REGISTRY[key]
        bucket = stock_period if contract.kind == "stock" else period
        definition = definitions[key]
        # Lock the definition to serialize cooperative publications. A later
        # observation must not be overwritten by a slow older publication.
        MetricDefinition.objects.select_for_update().get(pk=definition.pk)
        existing = MetricSnapshot.objects.filter(definition=definition,
            period_start=bucket.start, period_end=bucket.end)
        if existing.filter(calculated_at__gt=measured_at).exists():
            raise ValidationError("A newer metric observation already exists.")
        # A failed/unavailable calculation must not silently replace a good
        # observation. Leave it intact; read_snapshot reports its age.
        if values[0].status == "unavailable" and existing.filter(status="measured").exists():
            continue
        existing.exclude(dimension__in=[v.dimension for v in values]).delete()
        for value in values:
            MetricSnapshot.objects.update_or_create(definition=definition, dimension=value.dimension,
                period_start=bucket.start, period_end=bucket.end, defaults={
                    "run": run, "calculated_at": measured_at, "status": value.status,
                    "value": value.value,
                })


def capture(user, period):
    """Explicit admin-only collection, not invoked by GET. No historic stock backfill.

    Stock observations use today's UTC bucket and actual observation time;
    flow observations use the requested closed/partial period. Retained event
    records may change due to reversal/deletion. Scheduling, run reconciliation
    and transaction-isolation/concurrent-worker acceptance remain IW5.9.
    """
    authorize(user, "finance.issued_invoices")
    if not isinstance(period, Period) or period.end > timezone.now():
        raise ValidationError("Capture requires a bounded period ending no later than now.")
    run = MetricAggregationRun.objects.create()
    try:
        with transaction.atomic():
            definitions = sync_registry()
            # Order definition locks consistently across captures.
            list(MetricDefinition.objects.select_for_update().filter(
                pk__in=[d.pk for d in definitions.values()]).order_by("pk").values_list("pk", flat=True))
            readings = (*_customer_readings(period), *_subscription_readings(), *_financial_readings(period))
            measured_at = timezone.now()
            _publish(run, definitions, readings, period, measured_at)
            run.status = MetricAggregationRun.Status.SUCCEEDED
            run.finished_at = measured_at
            run.save(update_fields=["status", "finished_at"])
    except Exception:
        MetricAggregationRun.objects.filter(pk=run.pk).update(
            status=MetricAggregationRun.Status.FAILED, finished_at=timezone.now())
        raise
    return run


def read_snapshot(user, key, period):
    """Authorized exact-period read. No source scan, no user-supplied scope."""
    contract = authorize(user, key)
    if not isinstance(period, Period):
        raise ValidationError("Invalid reporting period.")
    rows = MetricSnapshot.objects.filter(definition__key=key,
        definition__version=contract.version, run__status=MetricAggregationRun.Status.SUCCEEDED,
        period_start=period.start, period_end=period.end).order_by("dimension")
    now = timezone.now()
    result = []
    for row in rows.values("dimension", "value", "status", "calculated_at"):
        stale = now - row["calculated_at"] > timedelta(seconds=contract.freshness_seconds)
        reading = Reading(key, row["value"], row["dimension"], row["status"])
        if not _valid_dimension(reading):
            raise ValidationError("Invalid persisted metric dimension.")
        result.append({**row, "status": "stale" if stale and row["status"] == "measured" else row["status"]})
    return tuple(result) or ({"dimension": "", "value": None, "status": "unavailable", "calculated_at": None},)

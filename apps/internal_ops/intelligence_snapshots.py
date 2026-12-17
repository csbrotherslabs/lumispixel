"""IW5 snapshot publication; no dashboard request-time aggregation."""
from datetime import datetime, time, timedelta, timezone as utc_timezone
import re

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.billing.models import Subscription
from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from .intelligence_contracts import REGISTRY, Period, Reading, authorize, require_elapsed_period
from .intelligence_customers import _customer_readings, _subscription_readings
from .intelligence_finance import _financial_readings
from .intelligence_subscriptions import _subscription_intelligence
from .intelligence_people import _employee_readings, _support_readings
from .intelligence_resources import _ai_readings, _storage_readings
from .intelligence_risk import _system_readings, _approval_readings, _automation_readings, _email_readings
from .support_permissions import visible_tickets
from .intelligence_contracts import fresh_actor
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
        return reading.dimension in SUPPORTED_CURRENCIES
    if reading.key == "employee.by_department":
        return (reading.dimension == "" and reading.value == 0) or re.fullmatch(r"department:[1-9][0-9]*", reading.dimension) is not None
    if reading.key in ("subscription.active_by_plan", "subscription.by_provider_status") and reading.dimension == "":
        return reading.value == 0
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
            existing.filter(status="measured").update(refresh_failed_at=measured_at)
            continue
        existing.exclude(dimension__in=[v.dimension for v in values]).delete()
        for value in values:
            MetricSnapshot.objects.update_or_create(definition=definition, dimension=value.dimension,
                period_start=bucket.start, period_end=bucket.end, defaults={
                    "run": run, "calculated_at": measured_at, "refresh_failed_at": None, "status": value.status,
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
    return _capture(period, user=user)


def _capture(period, *, user=None, flow_only=False):
    """Trusted worker entry; never exposed as a request handler or task with arbitrary arguments."""
    require_elapsed_period(period)
    run = MetricAggregationRun.objects.create(requested_start=period.start, requested_end=period.end)
    try:
        with transaction.atomic():
            definitions = sync_registry()
            # Order definition locks consistently across captures.
            list(MetricDefinition.objects.select_for_update().filter(
                pk__in=[d.pk for d in definitions.values()]).order_by("pk").values_list("pk", flat=True))
            actor = fresh_actor(user) if user is not None else None
            if actor is not None:
                authorize(actor, "finance.issued_invoices")
            from .models import SupportTicket
            # Record observation start after locks, not completion time; long
            # scans crossing midnight must not be labeled next-day observations.
            measured_at = timezone.now()
            from .resource_history import resource_readings
            from .iw14_metrics import growth_readings
            readings = (*resource_readings(period, flow_only=flow_only), *_customer_readings(period), *_subscription_readings(), *_subscription_intelligence(period), *_financial_readings(period, include_reconciliation=True),
                        *_employee_readings(), *_support_readings(visible_tickets(actor) if actor is not None else SupportTicket.objects.all(), period),
                        *_ai_readings(period), *_storage_readings(), *_system_readings(actor,period),
                        *_approval_readings(actor), *_automation_readings(period), *_email_readings(period), *growth_readings(period))
            if {r.key for r in readings} != set(REGISTRY):
                raise ValidationError("Incomplete metric capture.")
            from .intelligence_reconciliation import reconcile_readings
            readings = reconcile_readings(readings)
            if flow_only:
                readings = tuple(r for r in readings if REGISTRY[r.key].kind == "flow")
            _publish(run, definitions, readings, period, measured_at)
            run.unavailable_count = sum(v.status == "unavailable" for v in readings)
            run.status = (MetricAggregationRun.Status.PARTIAL if run.unavailable_count
                          else MetricAggregationRun.Status.SUCCEEDED)
            run.finished_at = timezone.now()
            run.save(update_fields=["status", "finished_at", "unavailable_count"])
    except Exception:
        failed_at = timezone.now()
        MetricAggregationRun.objects.filter(pk=run.pk).update(
            status=MetricAggregationRun.Status.FAILED, finished_at=failed_at)
        day = _current_day(run.started_at)
        # Only mark observations older than this failed attempt. A concurrent
        # successful newer publication must not be marked stale by it.
        from django.db.models import Q
        MetricSnapshot.objects.filter(status="measured", calculated_at__lt=run.started_at,
            definition__key__in=REGISTRY.keys()).filter(
            (Q(pk__in=[]) if flow_only else Q(definition__kind="stock", period_start=day.start, period_end=day.end))
            | Q(definition__kind="flow", period_start=period.start, period_end=period.end)
        ).update(refresh_failed_at=failed_at)
        raise
    return run


def read_snapshot(user, key, period):
    """Authorized exact-period read. No source scan, no user-supplied scope."""
    contract = authorize(user, key)
    if not isinstance(period, Period):
        raise ValidationError("Invalid reporting period.")
    now = timezone.now()
    rows = MetricSnapshot.objects.filter(calculated_at__lte=now, definition__key=key,
        definition__version=contract.version,
        run__status__in=(MetricAggregationRun.Status.SUCCEEDED, MetricAggregationRun.Status.PARTIAL),
        period_start=period.start, period_end=period.end,
        **{"definition__" + field: value for field, value in contract.metadata().items()}
    ).order_by("dimension")
    # Historical stocks are observations; assess proximity to period close.
    freshness_reference = min(now, period.end) if contract.kind == "stock" else now
    result = []
    for row in rows.values("dimension", "value", "status", "calculated_at", "refresh_failed_at", "run_id"):
        stale = (row["refresh_failed_at"] is not None or
                 freshness_reference - row["calculated_at"] > timedelta(seconds=contract.freshness_seconds))
        reading = Reading(key, row["value"], row["dimension"], row["status"])
        if not _valid_dimension(reading):
            raise ValidationError("Invalid persisted metric dimension.")
        result.append({**row, "status": "stale" if stale and row["status"] == "measured" else row["status"]})
    return tuple(result) or ({"dimension": "", "value": None, "status": "unavailable", "calculated_at": None,
                               "refresh_failed_at": None, "run_id": None},)

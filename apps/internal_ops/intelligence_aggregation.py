"""Opt-in scheduled collection. PostgreSQL transaction lock is the worker fence."""
from datetime import timedelta
from django.conf import settings
from django.db import connection, transaction, OperationalError
from django.utils import timezone
from .models import MetricAggregationLease, MetricAggregationRun, MetricSnapshot
from .intelligence_contracts import Period, authorize
from .intelligence_snapshots import _capture, _current_day
from .intelligence_history import days

KEY="executive"
INTERVAL=15
RETENTION_DAYS=400


def _isolation():
    # All source reads in a worker transaction use a coherent PG snapshot.
    # Must precede the first SQL statement inside the outer transaction.
    if connection.vendor=="postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")


def scheduled_capture():
    if not getattr(settings,"IW5_AGGREGATION_ENABLED",False):
        return {"status":"disabled"}
    if connection.vendor!="postgresql" or connection.in_atomic_block:
        raise RuntimeError("Scheduled aggregation requires outermost PostgreSQL transaction.")
    MetricAggregationLease.objects.get_or_create(key=KEY)
    now=timezone.now()
    slot=now.replace(minute=now.minute//INTERVAL*INTERVAL,second=0,microsecond=0)
    try:
        with transaction.atomic():
            _isolation()
            lease=MetricAggregationLease.objects.select_for_update().get(key=KEY)
            if lease.last_slot and lease.last_slot>=slot:
                return {"status":"duplicate"}
            day=_current_day(now)
            # Yesterday is re-observed every slot to pick up late outcomes.
            # Today is an actual stock observation, never a reconstructed close.
            run=_capture(Period(day.start-timedelta(days=1),day.start))
            lease.last_slot=slot
            lease.last_success_at=timezone.now()
            lease.last_error_code=""
            lease.save(update_fields=["last_slot","last_success_at","last_error_code"])
            return {"status":run.status,"run_id":run.pk,"unavailable_count":run.unavailable_count}
    except OperationalError as exc:
        # Repeatable-read concurrent coordinator update may serialize-fail.
        # A later Beat tick retries; do not mark a completed slot failed.
        cause=exc.__cause__
        if getattr(cause,"sqlstate",None)=="40001" or getattr(cause,"pgcode",None)=="40001":
            return {"status":"contention"}
        _record_failure(slot,now)
        raise
    except Exception:
        _record_failure(slot,now)
        raise


def _record_failure(slot,now):
    # Outer rollback removes all attempted publications. Persist a safe
    # failure record after rollback; a successful newer slot takes priority.
    with transaction.atomic():
        lease=MetricAggregationLease.objects.select_for_update().get(key=KEY)
        if not lease.last_slot or lease.last_slot<slot:
            day=_current_day(now)
            MetricAggregationRun.objects.create(requested_start=day.start-timedelta(days=1),
                requested_end=day.start,status="failed",finished_at=timezone.now())
            from django.db.models import Q
            MetricSnapshot.objects.filter(status="measured",calculated_at__lt=slot).filter(
                Q(definition__kind="stock",period_start=day.start,period_end=day.end) |
                Q(definition__kind="flow",period_start=day.start-timedelta(days=1),period_end=day.start)
            ).update(refresh_failed_at=timezone.now())
            lease.last_error_code="capture_failed"
            lease.save(update_fields=["last_error_code"])


def backfill(user,period):
    """Explicit admin-only, bounded daily flow repair. No broker task arguments."""
    authorize(user,"finance.issued_invoices")
    buckets=days(period,maximum=7)
    return tuple(_capture(bucket,user=user,flow_only=True).pk for bucket in buckets)


def retention_preview(user):
    authorize(user,"finance.issued_invoices")
    cutoff=_current_day(timezone.now()).start-timedelta(days=RETENTION_DAYS)
    return {"cutoff":cutoff,"snapshots":MetricSnapshot.objects.filter(period_end__lte=cutoff).count(),
            "unreferenced_runs":MetricAggregationRun.objects.filter(finished_at__lt=cutoff,
                metricsnapshot__isnull=True).count()}


def aggregation_health(user):
    authorize(user,"finance.issued_invoices")
    row=MetricAggregationLease.objects.filter(key=KEY).values("last_slot","last_success_at","last_error_code").first()
    if not row:
        return {"status":"unavailable","last_success_at":None}
    stale=not row["last_success_at"] or timezone.now()-row["last_success_at"]>timedelta(hours=1)
    return {**row,"status":"stale" if stale or row["last_error_code"] else "observed"}

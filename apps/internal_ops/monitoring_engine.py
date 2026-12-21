"""IW11 execution and latest-state projection. Database-only request path."""
import logging
from http.client import HTTPException as http_client_error
from datetime import timedelta
from time import monotonic
from uuid import uuid4

from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import system_monitoring as legacy
from .monitoring_contracts import configured, display_status, registry, safe_metrics
from . import monitoring_dependencies as dependencies
from .models import DependencyHealthState, HealthObservation, MonitoringLease, MonitoringRun, SystemAlert
from .monitoring_db import database_budget, bounded_transaction

logger = logging.getLogger(__name__)
LEASE_SECONDS = 90
QUEUE_SECONDS = 600
TERMINAL = ("succeeded", "partial", "failed")


def request_run(kind, *, now=None, key=None):
    now = now or timezone.now()
    if kind not in ("manual", "scheduled", "command"):
        raise ValueError("Unsupported monitoring request")
    interval = settings.IW11_MONITOR_INTERVAL_SECONDS if kind == "scheduled" else 60
    key = key or f"{kind}:{int(now.timestamp()) // interval}"
    return MonitoringRun.objects.get_or_create(key=key, defaults={
        "kind": kind, "requested_at": now,
    })[0]


def _locked_lease():
    return MonitoringLease.objects.select_for_update().get_or_create(key="system")[0]


def _expire(lease, now):
    if lease.token and lease.expires_at <= now:
        MonitoringRun.objects.filter(pk=lease.run_key, status="running").update(
            status="failed", finished_at=now, error_code="lease_expired")
        lease.run_key, lease.token, lease.expires_at = "", None, None
        lease.save(update_fields=["run_key", "token", "expires_at"])


@bounded_transaction()
def claim(key):
    lease = _locked_lease()
    now = timezone.now()
    _expire(lease, now)
    if lease.token:
        return None
    run = MonitoringRun.objects.select_for_update().get(pk=key)
    if run.status != "queued":
        return None
    if run.requested_at < now - timedelta(seconds=QUEUE_SECONDS):
        run.status, run.finished_at, run.error_code = "failed", now, "request_expired"
        run.save(update_fields=["status", "finished_at", "error_code"])
        return None
    token = uuid4()
    lease.run_key, lease.token, lease.expires_at = key, token, now + timedelta(seconds=LEASE_SECONDS)
    lease.save(update_fields=["run_key", "token", "expires_at"])
    run.status, run.started_at = "running", now
    run.save(update_fields=["status", "started_at"])
    return token


def _probe(contract):
    checks = {
        "platform.database": legacy._check_database,
        "platform.celery_broker": legacy._check_celery_broker,
        "platform.gallery_storage": legacy._check_gallery_storage,
    }
    if contract.external_source:
        return (contract, timezone.now(), "unavailable" if configured(contract) else "not_configured", None, "provider_required", {}, None)
    if not configured(contract):
        return (contract, timezone.now(), "not_configured", None, "not_enabled", {}, None)
    started = monotonic()
    if contract.key in dependencies.ADAPTERS:
        try:
            status, metrics, source_at, reason = dependencies.ADAPTERS[contract.key]()
        except SoftTimeLimitExceeded:
            raise
        except (OSError, http_client_error):
            status, metrics, source_at, reason = ("unhealthy", {}, None, "probe_failed") if contract.key == "platform.application_http" else dependencies.unavailable("collection_failed")
        except Exception:
            status, metrics, source_at, reason = dependencies.unavailable("collection_failed")
        elapsed = min(round((monotonic() - started) * 1000), 2147483647)
        latency = elapsed if contract.key == "platform.application_http" and status in ("healthy", "unhealthy") else None
        return (contract, timezone.now(), status, latency, reason, safe_metrics(contract, metrics), source_at)
    try:
        checks[contract.key]()
        status, reason = "healthy", ""
    except SoftTimeLimitExceeded:
        raise
    except Exception:
        # Fixed reason only; never serialize exception content or provider topology.
        status, reason = "unhealthy", "probe_failed"
    return (contract, timezone.now(), status, min(round((monotonic() - started) * 1000), 2147483647), reason)


def _latest():
    return {row.dependency: row.observation for row in
            DependencyHealthState.objects.filter(dependency__in=[c.key for c in registry()]).select_related("observation")}


@transaction.atomic
def publish(key, token, readings, *, include_legacy=False):
    with database_budget(statement_ms=5000,lock_ms=2000):
        return _publish(key,token,readings,include_legacy=include_legacy)


def _publish(key, token, readings, *, include_legacy=False):
    lease = _locked_lease()
    now = timezone.now()
    _expire(lease, now)
    if lease.run_key != key or lease.token != token:
        return None  # Fence late or superseded workers before any writes or notifications.
    run = MonitoringRun.objects.select_for_update().get(pk=key)
    if run.status != "running":
        return None
    results = []
    partial = False
    collection_failed = False
    contracts = {c.key: c for c in registry()}
    from .incident_engine import locked_state, evaluate
    # Stable lock ordering across publication, reconciliation and employee actions.
    if len(readings) > len(contracts) or len({row[0].key for row in readings}) != len(readings):
        raise ValueError("Duplicate or excessive observations")
    for row in sorted(readings,key=lambda item:item[0].key):
        contract, stamp, status, latency, reason = row[:5]
        metrics, source_at = row[5:] if len(row) == 7 else ({}, None)
        if contract.external_source or contracts.get(contract.key) != contract or timezone.is_naive(stamp) or stamp > now:
            raise ValueError("Invalid observation contract or timestamp")
        if source_at is not None and (timezone.is_naive(source_at) or source_at > stamp):
            status, latency, reason, metrics, source_at = "unavailable", None, "invalid_source_time", {}, None
        reason = reason if reason in ("", "not_enabled", "probe_failed", "http_unavailable", "unexpected_response",
            "unsupported", "no_evidence", "configuration_changed", "no_worker_reply", "source_stale",
            "provider_required", "collection_failed", "invalid_source_time") else "collection_failed"
        if reason == "collection_failed":
            collection_failed = True
        locked_state(contract.key)
        observation = HealthObservation.objects.create(run=run, dependency=contract.key,
            contract_version=contract.version, observed_at=stamp, status=status,
            latency_ms=latency, reason=reason, metrics=safe_metrics(contract, metrics) if status in ("observed", "healthy", "degraded", "unhealthy") else {}, source_observed_at=source_at)
        state = DependencyHealthState.objects.filter(pk=contract.key).select_related("observation").first()
        if state is None or state.observation.contract_version != contract.version or state.observation.observed_at < stamp:
            DependencyHealthState.objects.update_or_create(dependency=contract.key,
                defaults={"observation": observation})
            try:
                with transaction.atomic():
                    evaluate(contract, observation, now=now)
            except SoftTimeLimitExceeded:
                raise
            except Exception:
                partial = True
                logger.warning("IW11 incident policy evaluation failed")
        results.append(legacy._result(contract.key, contract.component, status == "healthy",
            contract.label, status.replace("_", " ").capitalize(),
            "critical" if status == "unhealthy" else "warning" if status == "degraded" else "info", latency))
    if include_legacy:
        try:
            with transaction.atomic():
                results.extend(legacy.run_legacy_operational_checks())
        except SoftTimeLimitExceeded:
            raise
        except Exception:
            partial = True
            logger.warning("IW11 legacy operational checks failed")
    run.status = "partial" if partial or collection_failed else "succeeded"
    run.error_code = "legacy_sync_failed" if partial else "collection_failed" if collection_failed else ""
    run.finished_at = timezone.now()
    run.save(update_fields=["status", "error_code", "finished_at"])
    lease.run_key, lease.token, lease.expires_at = "", None, None
    lease.save(update_fields=["run_key", "token", "expires_at"])
    return results


@bounded_transaction()
def fail(key, token):
    lease = _locked_lease()
    if lease.run_key != key or lease.token != token:
        return
    MonitoringRun.objects.filter(pk=key, status="running").update(
        status="failed", finished_at=timezone.now(), error_code="execution_failed")
    lease.run_key, lease.token, lease.expires_at = "", None, None
    lease.save(update_fields=["run_key", "token", "expires_at"])


def execute(key):
    token = claim(key)
    if token is None:
        return []
    try:
        run = MonitoringRun.objects.get(pk=key)
        latest = _latest()
        now = timezone.now()
        due = [c for c in registry() if not c.external_source and (run.kind != "scheduled" or c.key not in latest
               or latest[c.key].contract_version != c.version
               or (configured(c) != (latest[c.key].status != "not_configured"))
               or latest[c.key].observed_at <= now - timedelta(seconds=c.interval))]
        readings = [_probe(c) for c in due]
        result = publish(key, token, readings, include_legacy=run.kind != "scheduled")
        return result if result is not None else []
    except Exception:
        try:
            fail(key, token)
        except Exception:
            logger.warning("IW11 could not record execution failure")
        raise


def tick():
    """Trusted scheduled dispatcher; queued web requests need no request-time broker call."""
    with transaction.atomic(), database_budget(statement_ms=5000,lock_ms=2000):
        lease = _locked_lease()
        now = timezone.now()
        _expire(lease, now)
        if lease.token:
            return "busy"
        expired = list(MonitoringRun.objects.filter(status="queued",
            requested_at__lt=now - timedelta(seconds=QUEUE_SECONDS)).order_by("requested_at").values_list("pk", flat=True)[:100])
        MonitoringRun.objects.filter(pk__in=expired, status="queued").update(
            status="failed", finished_at=now, error_code="request_expired")
        manual = MonitoringRun.objects.filter(kind="manual", status="queued",
            requested_at__gte=now - timedelta(seconds=QUEUE_SECONDS)).order_by("requested_at").first()
    if manual:
        return "manual" if execute(manual.pk) else "no_publication"
    if settings.IW11_MONITORING_ENABLED:
        run = request_run("scheduled", now=now)
        if run.status != "queued":
            return "already_processed"
        execute(run.pk)
        return "scheduled"
    return "disabled"


def latest_checks(user, actor, *, now=None):
    from .access import can_view_system_key
    now = now or timezone.now()
    allowed = [c for c in registry() if can_view_system_key(user, c.key, actor)]
    if not allowed:
        return []
    latest = {row.dependency: row.observation for row in DependencyHealthState.objects.filter(
        dependency__in=[c.key for c in allowed]).select_related("observation")}
    result = []
    for contract in allowed:
        observation = latest.get(contract.key)
        status = display_status(contract, observation, now)
        values = safe_metrics(contract, observation.metrics) if observation and status in ("observed", "healthy", "degraded", "unhealthy") else {}
        result.append({"key": contract.key, "label": contract.label, "component": contract.component,
            "status": status, "status_label": status.replace("_", " ").capitalize(),
            "observed_at": (observation.source_observed_at or observation.observed_at) if observation else None,
            "critical": contract.critical, "version": contract.version, "interval": contract.interval, "freshness": contract.freshness,
            "external_source": contract.external_source, "capabilities": contract.capabilities, "metric_values": values,
            "metrics": [{"label": label, "value": values[key]} for key, label in contract.metric_labels if key in values],
            "latency_ms": observation.latency_ms if observation and status in ("healthy", "degraded", "unhealthy") else None,
            "detail": contract.source})
    return result


def prune(*, now=None, batch_size=1000):
    """One bounded batch; preserve latest observations and in-flight runs."""
    if not 1 <= batch_size <= 5000:
        raise ValueError("Invalid retention batch size")
    cutoff = (now or timezone.now()) - timedelta(days=settings.IW11_MONITOR_RETENTION_DAYS)
    with transaction.atomic():
        lease = _locked_lease()
        if lease.token:
            return (0, 0)
        from .models import IncidentEvent
        ids = list(HealthObservation.objects.filter(observed_at__lt=cutoff)
            .exclude(pk__in=DependencyHealthState.objects.values("observation_id"))
            .exclude(pk__in=IncidentEvent.objects.filter(evidence_id__isnull=False).values("evidence_id"))
            .order_by("observed_at", "pk").values_list("pk", flat=True)[:batch_size])
        deleted, _ = HealthObservation.objects.filter(pk__in=ids).delete()
        keys = list(MonitoringRun.objects.filter(status__in=TERMINAL, finished_at__lt=cutoff,
            healthobservation__isnull=True).order_by("finished_at", "pk").values_list("pk", flat=True)[:batch_size])
        runs, _ = MonitoringRun.objects.filter(pk__in=keys).delete()
    return deleted, runs

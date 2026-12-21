"""Bounded IW11 dependency adapters. No customer identifiers or raw payloads."""
import http.client
import json
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from redis import Redis

from .models import MonitoringHeartbeat, MonitoringRun


def reading(status="observed", metrics=None, stamp=None, reason=""):
    return status, metrics or {}, stamp, reason


def unavailable(reason="no_evidence", stamp=None):
    return reading("unavailable", stamp=stamp, reason=reason)


def application_http():
    """Fixed loopback target; no redirects, credentials, or user-controlled URL."""
    port = settings.IW11_APPLICATION_PROBE_PORT
    if not 1 <= port <= 65535:
        return unavailable("not_enabled")
    host = urlsplit(settings.PUBLIC_BASE_URL).hostname or "localhost"
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        headers = {"Host": host, "Accept": "application/json"}
        # Only the trusted local probe path uses the same secure-proxy contract.
        if not settings.DEBUG:
            headers["X-Forwarded-Proto"] = "https"
        client.request("GET", "/health/live/", headers=headers)
        response = client.getresponse()
        if response.status == 503:
            return reading("unhealthy", reason="http_unavailable")
        if response.status != 200:
            return unavailable("unexpected_response")
        body = response.read(257)
        if len(body) > 256:
            return unavailable("unexpected_response")
        try:
            valid = json.loads(body) == {"status": "ok"}
        except (ValueError, UnicodeError):
            valid = False
        return reading("healthy") if valid else unavailable("unexpected_response")
    finally:
        client.close()


def database_activity():
    if connection.vendor != "postgresql":
        return unavailable("unsupported")
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET LOCAL statement_timeout = '2000ms'")
        cursor.execute("""
            SELECT count(*),
                   count(*) FILTER (WHERE xact_start < now() - interval '60 seconds'),
                   current_setting('max_connections')::integer
            FROM pg_stat_activity
            WHERE datname = current_database() AND backend_type = 'client backend'
        """)
        sessions, long_transactions, limit = cursor.fetchone()
        cursor.execute("SET LOCAL statement_timeout = DEFAULT")
    # Current DB sessions are not the cluster or the pool denominator.
    return reading(metrics={"database_sessions": sessions, "cluster_connection_limit": limit,
                            "visible_long_transactions": long_transactions})


def worker_responses():
    from apps.ai_engine.models import WorkerObservation
    row = WorkerObservation.objects.filter(pk=1).values(
        "observed_at", "status", "responding_workers", "default_queue_workers",
        "visual_queue_workers", "dedicated_queues").first()
    if not row:
        return unavailable()
    if row["dedicated_queues"] != settings.CELERY_DEDICATED_QUEUES_ENABLED:
        return unavailable("configuration_changed")
    stamp = row["observed_at"]
    if row["status"] != "observed" or not row["responding_workers"]:
        return unavailable("no_worker_reply", stamp)
    return reading(metrics={key: row[key] for key in ("responding_workers",
        "default_queue_workers", "visual_queue_workers") if row[key] is not None}, stamp=stamp)


def queue_backlog():
    # Support the deployed Redis transport default list layout only.
    options = settings.CELERY_BROKER_TRANSPORT_OPTIONS
    if urlsplit(settings.CELERY_BROKER_URL).scheme not in ("redis", "rediss"):
        return unavailable("unsupported")
    if set(options) - {"visibility_timeout", "priority_steps", "sep", "global_keyprefix"}:
        return unavailable("unsupported")
    if (options.get("priority_steps", [0, 3, 6, 9]) != [0, 3, 6, 9]
            or options.get("sep", "\x06\x16") != "\x06\x16"
            or options.get("global_keyprefix", "") or settings.CELERY_TASK_DEFAULT_QUEUE != "celery"):
        return unavailable("unsupported")
    queues = {"default_ready": "celery"}
    if settings.CELERY_DEDICATED_QUEUES_ENABLED:
        queues.update(automation_ready="automation", media_ready="media", visual_ready="visual_index")
    client = Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=2,
                            socket_timeout=2, retry_on_timeout=False)
    try:
        with client.pipeline(transaction=False) as pipe:
            for queue in queues.values():
                for priority in (0, 3, 6, 9):
                    pipe.llen(queue if priority == 0 else f"{queue}\x06\x16{priority}")
            counts = pipe.execute()
        if len(counts) != 4 * len(queues) or any(type(v) is not int or v < 0 for v in counts):
            return unavailable("unexpected_response")
        return reading(metrics={key: sum(counts[i*4:i*4+4]) for i, key in enumerate(queues)})
    finally:
        client.close()


def redis_memory():
    if urlsplit(settings.CELERY_BROKER_URL).scheme not in ("redis", "rediss"):
        return unavailable("unsupported")
    client = Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=2,
                            socket_timeout=2, retry_on_timeout=False)
    try:
        info = client.info("memory")
        used, limit = info.get("used_memory"), info.get("maxmemory")
        if type(used) is not int or used < 0:
            return unavailable("unexpected_response")
        metrics = {"used_bytes": used}
        if type(limit) is int and limit > 0:
            metrics["limit_bytes"] = limit
        return reading(metrics=metrics)
    finally:
        client.close()


def scheduler_heartbeat():
    stamp = MonitoringHeartbeat.objects.filter(pk="dispatcher").values_list("observed_at", flat=True).first()
    return reading("observed", stamp=stamp) if stamp else unavailable()


@transaction.atomic
def record_dispatcher_heartbeat():
    stamp = timezone.now()
    row, created = MonitoringHeartbeat.objects.select_for_update().get_or_create(
        key="dispatcher", defaults={"observed_at": stamp})
    if not created and row.observed_at < stamp:
        row.observed_at = stamp
        row.save(update_fields=["observed_at"])


def monitor_outcomes():
    now = timezone.now()
    rows = list(MonitoringRun.objects.exclude(kind="external").filter(status__in=("succeeded", "partial", "failed"),
        finished_at__gte=now-timedelta(minutes=15), finished_at__lte=now)
        .order_by("-finished_at", "-pk").values_list("status", "finished_at")[:5])
    if not rows:
        return unavailable()
    statuses = [status for status, _ in rows]
    return reading(metrics={"sample_runs": len(statuses), "failed_runs": statuses.count("failed"),
                            "partial_runs": statuses.count("partial")}, stamp=rows[0][1])


def email_delivery():
    from apps.notifications.models import EmailDelivery
    now = timezone.now()
    statuses = list(EmailDelivery.objects.filter(created_at__gte=now-timedelta(minutes=15), created_at__lte=now)
        .order_by("-created_at", "-pk").values_list("status", flat=True)[:100])
    if not statuses:
        return unavailable()
    return reading(metrics={"sample_deliveries": len(statuses), "accepted": statuses.count("sent"),
        "terminal_failures": sum(statuses.count(s) for s in ("dead", "failed")),
        "uncertain": statuses.count("uncertain")})


def _reconciliation(key):
    from apps.automation.reconciliation_health import latest
    result = latest(key)
    stamp = result["last_finished"]
    if not stamp or result["state"] == "Unknown":
        return unavailable()
    if result["state"] == "Stale":
        return unavailable("source_stale", stamp)
    status = {"Healthy": "healthy", "Degraded": "degraded", "Failed": "unhealthy"}[result["state"]]
    return reading(status, stamp=stamp)


def email_reconciliation():
    return _reconciliation("email")


def automation_reconciliation():
    return _reconciliation("exceptions")


def ai_processing():
    from apps.ai_engine.models import ProcessingAttempt
    now = timezone.now()
    outcomes = list(ProcessingAttempt.objects.filter(started_at__gte=now-timedelta(minutes=15), started_at__lte=now)
        .order_by("-started_at", "-pk").values_list("outcome", flat=True)[:100])
    if not outcomes:
        return unavailable()
    return reading(metrics={"sample_attempts": len(outcomes), "failed": outcomes.count("failed"),
                            "interrupted": outcomes.count("interrupted")})


def provider_required():
    return unavailable("provider_required")


ADAPTERS = {
    "platform.application_http": application_http,
    "platform.database_activity": database_activity,
    "platform.database_pool": provider_required,
    "platform.application_errors": provider_required,
    "platform.worker_responses": worker_responses,
    "platform.queue_backlog": queue_backlog,
    "platform.redis_memory": redis_memory,
    "platform.queue_age": provider_required,
    "platform.scheduler": scheduler_heartbeat,
    "platform.monitor_runs": monitor_outcomes,
    "platform.cdn_delivery": provider_required,
    "platform.email_delivery": email_delivery,
    "platform.email_reconciliation": email_reconciliation,
    "automation.reconciliation": automation_reconciliation,
    "platform.ai_processing": ai_processing,
}

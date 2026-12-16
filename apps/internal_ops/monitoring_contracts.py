"""Versioned, allowlisted IW11 evidence contracts. Never accept probe targets from HTTP."""
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings


@dataclass(frozen=True)
class Dependency:
    key: str
    label: str
    component: str
    interval: int
    freshness: int
    critical: bool
    capabilities: tuple
    source: str
    version: int = 1
    metric_labels: tuple = ()


def registry():
    interval = settings.IW11_MONITOR_INTERVAL_SECONDS
    return (
        Dependency("platform.database", "Database connectivity", "Database", interval, interval * 3, True,
                   ("Account access", "Bookings", "Gallery management"), "Lightweight database query"),
        Dependency("platform.celery_broker", "Celery/Redis connectivity", "Celery broker", interval, interval * 3, True,
                   ("Background processing",), "Redis PING; not worker health"),
        Dependency("platform.gallery_storage", "B2 object storage connectivity", "Gallery storage", 300, 900, False,
                   ("Gallery delivery",), "Read-only bucket metadata; not upload or download health"),
        Dependency("platform.application_http", "Application HTTP liveness", "Application", interval, interval * 3, True,
                   ("Web application",), "Opt-in loopback HTTP liveness; not public availability"),
        Dependency("platform.database_activity", "Database connection activity", "Database", 300, 900, False,
                   ("Database operations",), "Current database sessions and visible long transactions; cluster limit is not a pool limit",
                   metric_labels=(("database_sessions", "Database sessions"), ("cluster_connection_limit", "Cluster connection limit"),
                                  ("visible_long_transactions", "Visible transactions over 60s"))),
        Dependency("platform.database_pool", "Database pool saturation", "Database", 300, 900, False,
                   ("Database operations",), "Requires pool or provider telemetry"),
        Dependency("platform.application_errors", "Application HTTP error rates", "Application", 300, 900, False,
                   ("Web application",), "Requires an independent request telemetry source"),
        Dependency("platform.worker_responses", "Worker responses", "Background processing", 120, 300, False,
                   ("Background processing",), "Existing IW10 bounded worker replies; not authoritative inventory",
                   metric_labels=(("responding_workers", "Responding workers"), ("default_queue_workers", "Default queue responders"),
                                  ("visual_queue_workers", "Visual queue responders"))),
        Dependency("platform.queue_backlog", "Redis ready queue backlog", "Background processing", 120, 360, False,
                   ("Background processing",), "Redis list lengths for configured Celery queues and priority buckets; excludes reserved and scheduled jobs",
                   metric_labels=(("default_ready", "Default ready messages"), ("automation_ready", "Automation ready messages"),
                                  ("media_ready", "Media ready messages"), ("visual_ready", "Visual ready messages"))),
        Dependency("platform.queue_age", "Oldest ready message age", "Background processing", 120, 360, False,
                   ("Background processing",), "No trustworthy enqueue timestamp available without broker instrumentation"),
        Dependency("platform.scheduler", "Monitoring dispatch heartbeat", "Scheduler", 60, 180, False,
                   ("Scheduled background processing",), "Last execution of scheduled dispatcher task; not proof of Beat process health"),
        Dependency("platform.monitor_runs", "Monitoring execution outcomes", "Scheduler", 120, 360, False,
                   ("Monitoring",), "Latest up to five terminal monitoring runs finished in 15 minutes; not a historical error rate",
                   metric_labels=(("sample_runs", "Sampled runs"), ("failed_runs", "Failed runs"), ("partial_runs", "Partial runs"))),
        Dependency("platform.cdn_delivery", "Cloudflare media delivery", "Delivery", 300, 900, False,
                   ("Gallery delivery",), "No verified synthetic delivery target or provider telemetry configured"),
        Dependency("platform.email_delivery", "Email delivery evidence", "Email", 300, 900, False,
                   ("Transactional email",), "Latest up to 100 outbox records created in 15 minutes; sent means transport accepted, not inbox delivery",
                   metric_labels=(("sample_deliveries", "Sampled deliveries"), ("accepted", "Transport accepted"), ("terminal_failures", "Terminal failures"),
                                  ("uncertain", "Uncertain outcomes"))),
        Dependency("platform.email_reconciliation", "Email reconciliation heartbeat", "Email", 300, 300, False,
                   ("Transactional email",), "Existing reconciliation cache heartbeat; unavailable if not shared"),
        Dependency("platform.ai_processing", "AI processing evidence", "AI processing", 300, 900, False,
                   ("Intelligent image processing",), "Latest up to 100 IW10 observed attempts started in 15 minutes; not queue age or model endpoint health",
                   metric_labels=(("sample_attempts", "Sampled attempts"), ("failed", "Failed attempts"), ("interrupted", "Interrupted attempts"))),
    )


def configured(contract):
    switches = {
        "platform.gallery_storage": settings.GALLERY_STORAGE_BACKEND == "b2",
        "platform.application_http": bool(settings.IW11_APPLICATION_PROBE_PORT),
        "platform.worker_responses": getattr(settings, "IW10_WORKER_OBSERVATION_ENABLED", False),
        "platform.queue_backlog": settings.IW11_QUEUE_OBSERVATION_ENABLED,
    }
    return switches.get(contract.key, True)


def safe_metrics(contract, values):
    """Only fixed, non-negative integer measurements are persisted or displayed."""
    if not isinstance(values, dict):
        return {}
    return {key: values[key] for key, _ in contract.metric_labels
            if type(values.get(key)) is int and 0 <= values[key] <= 2**63 - 1}


def display_status(contract, observation, now):
    if not configured(contract):
        return "not_configured"
    if observation is None or observation.contract_version != contract.version:
        return "unavailable"
    source_at = observation.source_observed_at or observation.observed_at
    if observation.observed_at > now or source_at > now:
        return "unavailable"
    if now - source_at >= timedelta(seconds=contract.freshness) or now - observation.observed_at >= timedelta(seconds=contract.freshness):
        return "stale"
    if observation.status == "not_configured":
        return "unavailable"
    return observation.status

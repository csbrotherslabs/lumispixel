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


def registry():
    interval = settings.IW11_MONITOR_INTERVAL_SECONDS
    return (
        Dependency("platform.database", "Database connectivity", "Database", interval, interval * 3, True,
                   ("Account access", "Bookings", "Gallery management"), "Lightweight database query"),
        Dependency("platform.celery_broker", "Celery/Redis connectivity", "Celery broker", interval, interval * 3, True,
                   ("Background processing",), "Redis PING; not worker health"),
        Dependency("platform.gallery_storage", "B2 object storage connectivity", "Gallery storage", 300, 900, False,
                   ("Gallery delivery",), "Read-only bucket metadata; not upload or download health"),
    )


def configured(contract):
    return contract.key != "platform.gallery_storage" or settings.GALLERY_STORAGE_BACKEND == "b2"


def display_status(contract, observation, now):
    if not configured(contract):
        return "not_configured"
    if observation is None or observation.contract_version != contract.version:
        return "unavailable"
    if observation.observed_at > now:
        return "unavailable"
    if now - observation.observed_at >= timedelta(seconds=contract.freshness):
        return "stale"
    if observation.status == "not_configured":
        return "unavailable"
    return observation.status

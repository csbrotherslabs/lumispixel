"""Versioned, deterministic initial policies. No user-supplied thresholds."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    failure_samples: int
    recovery_samples: int
    severity: str
    metric: str = ""
    version: int = 1


# Preserve the existing immediate connectivity alert contract. New signals
# require distinct consecutive fresh samples; no unsupported health inference.
POLICIES = {
    "platform.database": Policy(1, 1, "sev2"),
    "platform.celery_broker": Policy(1, 1, "sev2"),
    "platform.gallery_storage": Policy(1, 1, "sev2"),
    "platform.application_http": Policy(2, 2, "sev2"),
    "platform.public_live": Policy(2, 2, "sev1"),
    "platform.public_ready": Policy(2, 2, "sev2"),
    "platform.cdn_delivery": Policy(2, 2, "sev2"),
    "platform.beat_process": Policy(2, 2, "sev2"),
    "platform.email_reconciliation": Policy(3, 2, "sev3", version=2),
    "automation.reconciliation": Policy(2, 2, "sev3"),
    "platform.host_cpu": Policy(3, 2, "sev3", "cpu"),
    "platform.host_memory": Policy(3, 2, "sev3", "memory"),
    "platform.host_disk": Policy(3, 2, "sev3", "disk"),
    "platform.database_pool": Policy(3, 2, "sev3", "pool"),
    "platform.redis_memory": Policy(3, 2, "sev3", "redis"),
}
ESCALATION_MINUTES = {"sev1": 5, "sev2": 15, "sev3": 60, "sev4": 240}


def classify(policy, status, metrics):
    if not policy.metric:
        return "failure" if status in ("unhealthy", "degraded") else "recovery" if status == "healthy" else "unknown"
    if status != "observed":
        return "unknown"
    if policy.metric == "cpu":
        numerator, denominator = metrics.get("busy_basis_points"), 10000
    elif policy.metric == "memory":
        total, available = metrics.get("total_bytes"), metrics.get("available_bytes")
        if type(total) is not int or type(available) is not int or not 0 <= available <= total:
            return "unknown"
        numerator, denominator = total-available, total
    else:
        keys = {"disk": ("used_bytes", "total_bytes"), "pool": ("used_connections", "connection_limit"),
                "redis": ("used_bytes", "limit_bytes")}
        a, b = keys[policy.metric]
        numerator, denominator = metrics.get(a), metrics.get(b)
    if type(numerator) is not int or type(denominator) is not int or numerator < 0 or denominator <= 0:
        return "unknown"
    # Provisional reviewable thresholds: 90% pressure, 80% recovery.
    return "failure" if numerator*100 >= denominator*90 else "recovery" if numerator*100 <= denominator*80 else "neutral"

"""Offline arithmetic only. Inputs must be actual sanitized per-cluster limits.

No configuration reads, network, runtime tuning or production certification.
"""
from dataclasses import dataclass


def count(value, *, positive=False):
    if type(value) is not int or value < int(positive):
        raise ValueError("Capacity counts must be nonnegative integers")
    return value


@dataclass(frozen=True)
class ConnectionPlan:
    # PostgreSQL ordinary slots, or Redis client slots, or pool client slots.
    limit: int
    reserved: int
    steady: int
    restart_overlap: int
    other: int
    required_free: int

    def evaluate(self):
        for field in ("limit", "reserved", "steady", "restart_overlap", "other",
                      "required_free"):
            count(getattr(self, field), positive=field in ("limit", "required_free"))
        if self.reserved >= self.limit:
            raise ValueError("Reserved slots must be below limit")
        remaining = self.limit - self.reserved - self.steady - self.restart_overlap - self.other
        return {"available_after_overlap": remaining,
                "required_free": self.required_free,
                "within_planned_headroom": remaining >= self.required_free}


def web_slots(replicas, workers, threads):
    return count(replicas, positive=True) * count(workers, positive=True) * count(threads, positive=True)


def login_redis_slots(replicas, workers, *, shared_enabled):
    # B.1 bounded pool is eight connections per web process, not per thread.
    if type(shared_enabled) is not bool:
        raise ValueError("Explicit shared-mode state required")
    processes = web_slots(replicas, workers, 1)
    return 8 * processes if shared_enabled else 0

"""Shared execution semantics; domain tables remain authoritative.

A committed claim records an attempt, not completion. Database-only handlers
must hold the execution row lock until domain effects and the terminal state
commit together. External effects belong in a separate durable outbox.
"""
from datetime import timedelta
from enum import Enum
from random import randint

from django.conf import settings


# Existing persisted code; shared by both database execution engines.
# A missing/contradictory claim is not evidence that effects rolled back.
OUTCOME_UNKNOWN = "LegacyExecutionOutcomeUnknown"


def has_active_attempt(history, number):
    if number <= 0:
        return False
    # A current claim is ambiguous if another attempt is still unfinished.
    # Read at most two narrow rows, under the caller's parent-row lock; do not
    # silently replay or repair conflicting historical evidence.
    unfinished = list(history.filter(finished_at__isnull=True).order_by()
                      .values_list("number", "outcome")[:2])
    return unfinished == [(number, "running")]


class ExecutionState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    RETRY = "retry"
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


def operational_state(engine, status, error=""):
    if engine not in {"platform", "workflow", "support"}:
        raise ValueError("Unknown execution engine")
    if engine in {"platform", "workflow"} and error == OUTCOME_UNKNOWN:
        return ExecutionState.UNCERTAIN
    if engine == "workflow" and status == "queued":
        return ExecutionState.PENDING
    if engine == "support":
        if status == "queued":
            return ExecutionState.SUCCEEDED  # notification records only
        if status == "superseded":
            return ExecutionState.SKIPPED
    return ExecutionState(status)


def retry_delay(number):
    base = min(3600, 30 * 2 ** min(max(number - 1, 0), 7))
    return timedelta(seconds=min(3600, base + randint(0, min(30, base // 4))))


def stale_claim_age():
    # Never reclaim an unlocked claim before the configured task hard limit.
    # A live transactional handler also owns the row lock.
    return timedelta(seconds=max(3600, settings.CELERY_TASK_TIME_LIMIT + 300))

"""Database-owned workflow attempts, with fenced transactional completion."""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.automation.execution_contracts import OUTCOME_UNKNOWN, has_active_attempt, retry_delay, stale_claim_age
from apps.automation.failure_policy import permanent_failure
from .models import AutomationExecution as Execution, WorkflowAttempt


@transaction.atomic
def claim(execution_id):
    row = Execution.objects.select_for_update().get(pk=execution_id)
    now = timezone.now()
    if row.status not in (Execution.Status.QUEUED, Execution.Status.RETRY):
        return None, row.status
    if row.available_at and row.available_at > now:
        return None, row.status
    if row.attempts >= row.max_attempts:
        row.status = Execution.Status.FAILED
        row.error = "RetryBudgetExhausted"
        row.finished_at = now
        row.save(update_fields=["status", "error", "finished_at"])
        return None, row.status
    row.attempts += 1
    row.status = Execution.Status.RUNNING
    row.started_at = now
    row.finished_at = None
    row.error = ""
    row.save(update_fields=["attempts", "status", "started_at", "finished_at", "error"])
    WorkflowAttempt.objects.create(execution=row, number=row.attempts, started_at=now)
    return row.attempts, row.status


def finish(row, status, error="", message="", *, interrupted=False):
    now = timezone.now()
    row.status = status
    row.error = error
    row.message = message[:500]
    row.finished_at = None if status == Execution.Status.RETRY else now
    row.available_at = now + retry_delay(row.attempts) if status == Execution.Status.RETRY else None
    row.save(update_fields=["status", "error", "message", "finished_at", "available_at"])
    changed = WorkflowAttempt.objects.filter(execution=row, number=row.attempts, finished_at__isnull=True).update(
        finished_at=now, outcome="interrupted" if interrupted else status, error_code=error)
    if changed != 1:
        raise RuntimeError("Missing active workflow attempt")


def _quarantine(row):
    row.status = Execution.Status.FAILED
    row.error = OUTCOME_UNKNOWN
    row.finished_at = timezone.now()
    row.available_at = None
    row.save(update_fields=["status", "error", "finished_at", "available_at"])


@transaction.atomic
def execute_claim(execution_id, number, handler):
    row = Execution.objects.select_for_update(of=("self",)).select_related("rule", "photographer").get(pk=execution_id)
    if row.status != Execution.Status.RUNNING or row.attempts != number:
        return row.status
    if row.started_at is None or not has_active_attempt(row.attempt_history, number):
        _quarantine(row)
        return row.status
    try:
        with transaction.atomic():
            if not row.rule.enabled or row.rule.photographer_id != row.photographer_id:
                performed, message = False, "Workflow rule is disabled or unavailable."
            else:
                performed, message = handler(row)
    except Exception as exc:
        status = Execution.Status.FAILED if permanent_failure(exc) or row.attempts >= row.max_attempts else Execution.Status.RETRY
        finish(row, status, type(exc).__name__[:100])
    else:
        finish(row, Execution.Status.SUCCEEDED if performed else Execution.Status.SKIPPED, message=message)
    return row.status


def recover_stale(limit=100):
    cutoff = timezone.now() - stale_claim_age()
    with transaction.atomic():
        rows = list(Execution.objects.select_for_update(skip_locked=True).filter(
            Q(started_at__lte=cutoff) | Q(started_at__isnull=True), status=Execution.Status.RUNNING).order_by("started_at", "pk")[:limit])
        for row in rows:
            # Historical RUNNING rows predate the committed-claim contract;
            # do not infer that their business effects rolled back.
            if row.started_at is None or not has_active_attempt(row.attempt_history, row.attempts):
                _quarantine(row)
                continue
            status = Execution.Status.FAILED if row.attempts >= row.max_attempts else Execution.Status.RETRY
            finish(row, status, "WorkerInterrupted", interrupted=True)
    return len(rows)

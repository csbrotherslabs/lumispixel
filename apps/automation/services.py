"""Durable transactional job execution; external effects require a separate outbox."""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .execution_contracts import OUTCOME_UNKNOWN, has_active_attempt, retry_delay, stale_claim_age
from .failure_policy import UnknownAutomationDefinition, permanent_failure
from .models import AutomationAttempt, AutomationJob
from .registry import definition


@transaction.atomic
def enqueue(*, photographer_id, kind, event_key, target_id):
    spec = definition(kind)
    if not event_key or len(event_key) > 255 or target_id <= 0:
        raise ValueError("Invalid automation identity")
    job, _ = AutomationJob.objects.get_or_create(
        photographer_id=photographer_id, kind=kind, event_key=event_key,
        defaults={"target_id": target_id, "max_attempts": spec.max_attempts},
    )
    if job.target_id != target_id:
        raise ValueError("Automation event identity collision")
    return job


@transaction.atomic
def claim(job_id):
    job = AutomationJob.objects.select_for_update().get(pk=job_id)
    now = timezone.now()
    if job.status not in (AutomationJob.Status.PENDING, AutomationJob.Status.RETRY) or job.available_at > now:
        return None, job.status
    if job.attempts >= job.max_attempts:
        job.status = AutomationJob.Status.FAILED
        job.error_code = "RetryBudgetExhausted"
        job.finished_at = now
        job.save(update_fields=["status", "error_code", "finished_at"])
        return None, job.status
    job.attempts += 1
    job.status = AutomationJob.Status.RUNNING
    job.claimed_at = now
    job.finished_at = None
    job.error_code = ""
    job.save(update_fields=["attempts", "status", "claimed_at", "finished_at", "error_code"])
    AutomationAttempt.objects.create(job=job, number=job.attempts, started_at=now, outcome="running")
    return job.attempts, job.status


def _finish(job, outcome, error="", *, interrupted=False):
    now = timezone.now()
    job.status = outcome
    job.error_code = error
    job.claimed_at = None
    job.finished_at = now if outcome in (AutomationJob.Status.SUCCEEDED, AutomationJob.Status.FAILED) else None
    if outcome == AutomationJob.Status.RETRY:
        job.available_at = now + retry_delay(job.attempts)
    job.save(update_fields=["status", "error_code", "claimed_at", "finished_at", "available_at"])
    changed = AutomationAttempt.objects.filter(job=job, number=job.attempts, finished_at__isnull=True).update(
        finished_at=now, outcome="interrupted" if interrupted else outcome, error_code=error)
    if changed != 1:
        raise RuntimeError("Missing active automation attempt")


def _quarantine(job):
    # Preserve attempts and existing evidence. No invented terminal attempt,
    # automatic replay or assertion about the original business effect.
    job.status = AutomationJob.Status.FAILED
    job.error_code = OUTCOME_UNKNOWN
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "error_code", "finished_at"])


@transaction.atomic
def execute_claim(job_id, number):
    # The claim commits before this transaction. The attempt number fences late
    # workers. Domain writes and final state still commit atomically.
    job = AutomationJob.objects.select_for_update().get(pk=job_id)
    if job.status != AutomationJob.Status.RUNNING or job.attempts != number:
        return job.status
    if job.claimed_at is None or not has_active_attempt(job.history, number):
        _quarantine(job)
        return job.status
    try:
        with transaction.atomic():
            try:
                spec = definition(job.kind)
            except KeyError:
                raise UnknownAutomationDefinition from None
            spec.handler(photographer_id=job.photographer_id, target_id=job.target_id)
    except Exception as exc:
        outcome = AutomationJob.Status.FAILED if permanent_failure(exc) or job.attempts >= job.max_attempts else AutomationJob.Status.RETRY
        _finish(job, outcome, type(exc).__name__[:100])
    else:
        _finish(job, AutomationJob.Status.SUCCEEDED)
    return job.status


def execute(job_id):
    number, status = claim(job_id)
    return execute_claim(job_id, number) if number is not None else status


def recover_stale_claims(limit=100):
    cutoff = timezone.now() - stale_claim_age()
    with transaction.atomic():
        rows = list(AutomationJob.objects.select_for_update(skip_locked=True).filter(
            Q(claimed_at__lte=cutoff) | Q(claimed_at__isnull=True), status=AutomationJob.Status.RUNNING
        ).order_by("claimed_at", "pk")[:limit])
        for job in rows:
            if job.claimed_at is None or not has_active_attempt(job.history, job.attempts):
                _quarantine(job)
                continue
            outcome = AutomationJob.Status.FAILED if job.attempts >= job.max_attempts else AutomationJob.Status.RETRY
            _finish(job, outcome, "WorkerInterrupted", interrupted=True)
    return len(rows)

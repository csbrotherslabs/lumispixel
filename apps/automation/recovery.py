from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.internal_ops.models import InternalAuditEvent
from .models import AutomationJob
from .registry import definition
from .failure_policy import PERMANENT_CODES
from .execution_contracts import OUTCOME_UNKNOWN


@transaction.atomic
def retry_failed(*, job_id, user, reason):
    # Initially restricted to active superusers; delegated roles require explicit policy.
    from apps.internal_ops.intelligence_contracts import fresh_actor
    user = fresh_actor(user)
    if not user.is_superuser:
        raise PermissionDenied("Automation recovery requires superuser access.")
    reason = (reason or "").strip()
    if not reason or len(reason) > 500:
        raise ValidationError("Provide a recovery reason of at most 500 characters.")
    job = AutomationJob.objects.select_for_update().get(pk=job_id)
    if job.status != AutomationJob.Status.FAILED:
        raise ValidationError("Only exhausted failed jobs can be retried.")
    try:
        spec = definition(job.kind)
    except KeyError:
        raise ValidationError("This automation handler is not registered.")
    if job.error_code == OUTCOME_UNKNOWN:
        raise ValidationError("Execution outcome is unknown. Reconcile business evidence before any new operation.")
    if job.error_code in PERMANENT_CODES:
        raise ValidationError("Permanent execution failure requires investigation; retry is not eligible.")
    if job.manual_recoveries or job.max_attempts > spec.max_attempts:
        raise ValidationError("Lifetime manual recovery budget exhausted.")
    previous_limit = job.max_attempts
    job.max_attempts = min(job.attempts + spec.max_attempts, 2 * spec.max_attempts)
    if job.max_attempts <= job.attempts:
        raise ValidationError("Lifetime attempt budget exhausted.")
    job.manual_recoveries += 1
    job.status = AutomationJob.Status.RETRY
    job.available_at = timezone.now()
    job.finished_at = None
    job.save(update_fields=["max_attempts", "status", "available_at", "finished_at", "manual_recoveries"])
    InternalAuditEvent.objects.create(
        actor=getattr(user, "employee_profile", None),
        category=InternalAuditEvent.Category.SYSTEM,
        action="automation.retry",
        target_type="automation_job",
        target_id=str(job.pk),
        summary="Authorized retry of failed automation",
        reason=reason,
        metadata={"user_id": str(user.pk), "photographer_id": job.photographer_id,
                  "previous_limit": previous_limit, "new_limit": job.max_attempts,
                  "attempts": job.attempts},
    )
    return job

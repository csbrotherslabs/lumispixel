"""Single audited recovery cycle for proven transactional workflow failures."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.automation.failure_policy import PERMANENT_CODES
from apps.automation.execution_contracts import OUTCOME_UNKNOWN
from apps.internal_ops.intelligence_contracts import fresh_actor
from apps.internal_ops.models import InternalAuditEvent
from .models import AutomationExecution


@transaction.atomic
def retry_failed(execution_id, user, reason):
    actor = fresh_actor(user)
    if not actor.is_superuser:
        raise PermissionDenied
    reason = (reason or "").strip()
    if not reason or len(reason) > 500:
        raise ValidationError("Provide a recovery reason of at most 500 characters.")
    row = AutomationExecution.objects.select_for_update(of=("self",)).select_related("rule").get(pk=execution_id)
    if (row.status != "failed" or row.error in PERMANENT_CODES or row.error == OUTCOME_UNKNOWN
            or not row.rule.enabled or row.rule.photographer_id != row.photographer_id
            or row.max_attempts > 6 or row.attempts >= 12
            or not row.attempt_history.filter(number=row.attempts, finished_at__isnull=False,
                                              outcome__in=["failed", "interrupted"]).exists()
            or InternalAuditEvent.objects.filter(action="automation.workflow.retry",
                target_type="workflow_execution", target_id=str(row.pk)).exists()):
        raise ValidationError("Workflow recovery is not eligible.")
    previous_limit = row.max_attempts
    row.max_attempts = min(row.attempts + 6, 12)
    row.status = "retry"
    row.available_at = timezone.now()
    row.finished_at = None
    row.save(update_fields=["max_attempts", "status", "available_at", "finished_at"])
    InternalAuditEvent.objects.create(actor=getattr(actor, "employee_profile", None),
        category=InternalAuditEvent.Category.SYSTEM, action="automation.workflow.retry",
        target_type="workflow_execution", target_id=str(row.pk), summary="Authorized workflow recovery",
        reason=reason, metadata={"user_id": str(actor.pk), "previous_limit": previous_limit,
                                "new_limit": row.max_attempts})
    return row

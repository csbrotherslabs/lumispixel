from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import EmailDelivery, EmailRecoveryEvent
from .lifecycle import eligible
from .suppression import is_suppressed
from .evidence import has_submission_evidence

@transaction.atomic
def requeue_dead(*, delivery_id, user, reason):
    from apps.internal_ops.intelligence_contracts import fresh_actor
    from django.core.exceptions import PermissionDenied
    try:
        user = fresh_actor(user)
    except PermissionDenied:
        raise ValidationError("Active superuser required.") from None
    if not user.is_superuser:
        raise ValidationError("Active superuser required.")
    reason = (reason or "").strip()
    if not reason or len(reason) > 500:
        raise ValidationError("Provide a recovery reason, up to 500 characters.")
    row = EmailDelivery.objects.select_for_update().get(pk=delivery_id)
    if (row.status != EmailDelivery.Status.DEAD or row.sensitive or row.payload_purged_at
            or row.supersession_scope or (row.expires_at and row.expires_at <= timezone.now())
            or not eligible(row)):
        raise ValidationError("Delivery is not eligible for manual retry.")
    attempt = row.attempt_history.filter(number=row.attempt_count, outcome="dead", finished_at__isnull=False).first()
    if (not attempt or row.attempt_count >= 7 or row.attempt_limit > 6 or row.failure_kind not in ("transient", "permanent")
            or row.last_error in ("VerifiedNotAccepted", "RecipientSuppressed")
            or row.attempt_history.filter(outcome__in=("uncertain", "sent", "manual_accepted", "manual_not_accepted")).exists()
            or has_submission_evidence(attempt) or row.brevo_events.exists() or is_suppressed(row)
            or EmailRecoveryEvent.objects.filter(delivery=row).exists()):
        raise ValidationError("Delivery has no eligible verified failure or recovery budget is exhausted.")
    EmailRecoveryEvent.objects.create(delivery=row, actor_id=str(user.pk), reason=reason,
        previous_attempt_limit=row.attempt_limit)
    row.attempt_limit = row.attempt_count + 1
    row.status = EmailDelivery.Status.PENDING
    row.next_attempt_at = None
    row.dead_at = None
    row.save(update_fields=["attempt_limit", "status", "next_attempt_at", "dead_at"])
    return row

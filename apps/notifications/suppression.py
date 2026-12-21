"""Conservative suppression for authenticated, attributable provider failures.

Do not infer transactional opt-out from an unsubscribe or temporary bounce.
No historical bulk activation, no automatic clearance, no recipient mutation.
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .evidence import credible_timestamp, recipient_hashes, unique_message
from .models import EmailRecipientSuppression

SUPPRESS_EVENTS = frozenset({"hard_bounce", "invalid_email", "spam"})


def is_suppressed(delivery):
    return EmailRecipientSuppression.objects.filter(
        recipient_hash__in=recipient_hashes(delivery), active=True).exists()


@transaction.atomic
def observe(event, attempt):
    if (event.event not in SUPPRESS_EVENTS or attempt is None or attempt.transport != "brevo"
            or event.delivery_id != attempt.delivery_id or attempt.provider_message_id != event.provider_message_id
            or not unique_message(attempt) or event.recipient_hash not in recipient_hashes(attempt.delivery)
            or not credible_timestamp(attempt, event)):
        return False
    row, created = EmailRecipientSuppression.objects.select_for_update().get_or_create(
        recipient_hash=event.recipient_hash, defaults={"reason": event.event, "source_event": event,
            "last_event_at": event.occurred_at})
    if created:
        return True
    cutoff = int(row.cleared_at.timestamp()*1000) if row.cleared_at else 0
    if event.occurred_at <= max(row.last_event_at, cutoff):
        return False
    row.active = True
    row.reason = event.event
    row.source_event = event
    row.last_event_at = event.occurred_at
    row.save(update_fields=["active", "reason", "source_event", "last_event_at", "updated_at"])
    return True


def observe_bound_attempt(attempt):
    # A failure callback may have arrived before the API response supplied
    # the message ID. Process the latest relevant event per recipient now.
    if not attempt.provider_message_id or not unique_message(attempt):
        return
    for key in sorted(recipient_hashes(attempt.delivery)):
        event = attempt.delivery.brevo_events.filter(
            provider_message_id=attempt.provider_message_id, recipient_hash=key,
            event__in=SUPPRESS_EVENTS,
            occurred_at__gte=int(attempt.started_at.timestamp()*1000)-300000,
            occurred_at__lte=int(timezone.now().timestamp()*1000)+300000,
        ).order_by("-occurred_at", "-pk").first()
        if event:
            observe(event, attempt)


@transaction.atomic
def clear(*, recipient_hash, user, reason):
    from apps.internal_ops.intelligence_contracts import fresh_actor
    from apps.internal_ops.models import InternalAuditEvent
    actor = fresh_actor(user)
    if not actor.is_superuser:
        raise PermissionDenied
    reason = (reason or "").strip()
    if not reason or len(reason) > 500:
        raise ValidationError("Provide a verified clearance reason, maximum 500 characters.")
    row = EmailRecipientSuppression.objects.select_for_update().filter(recipient_hash=recipient_hash, active=True).first()
    if row is None:
        raise ValidationError("No active suppression.")
    row.active = False
    row.cleared_at = timezone.now()
    row.save(update_fields=["active", "cleared_at", "updated_at"])
    InternalAuditEvent.objects.create(actor=getattr(actor, "employee_profile", None),
        category=InternalAuditEvent.Category.SYSTEM, action="automation.email.suppression.clear",
        target_type="email_suppression", target_id=row.recipient_hash,
        summary="Verified recipient suppression clearance", reason=reason,
        metadata={"user_id": str(actor.pk), "previous_reason": row.reason})
    return row

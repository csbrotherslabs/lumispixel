"""Durable support notification queue; EmailDelivery owns transport retry."""
import logging
from apps.automation.execution_contracts import retry_delay
from apps.automation.failure_policy import PermanentExecutionError, permanent_failure, PERMANENT_CODES

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from .models import InternalAuditEvent, SupportNotificationEvent as Event, SupportTicket
from . import support_notifications as notifications

logger = logging.getLogger(__name__)


def record_event(ticket, kind, *, comment=None, **context):
    return Event.objects.create(ticket=ticket, kind=kind, comment=comment, context=context)


@transaction.atomic
def process_event(event_id, callback=None):
    event = Event.objects.select_for_update().get(pk=event_id)
    if event.status not in (Event.Status.PENDING, Event.Status.RETRY) or event.available_at > timezone.now():
        return event.status
    if event.attempts >= event.max_attempts:
        event.status = Event.Status.FAILED
        event.error_code = "RetryBudgetExhausted"
        event.finished_at = timezone.now()
        event.save(update_fields=["status", "error_code", "finished_at"])
        return event.status
    ticket = SupportTicket.objects.select_for_update().get(pk=event.ticket_id)
    event.attempts += 1
    try:
        with transaction.atomic():
            if event.kind == "created":
                (callback or notifications.notify_ticket_created)(ticket)
            elif event.kind in {"customer_reply", "staff_reply"}:
                if not event.comment_id or event.comment.ticket_id != ticket.pk or event.comment.is_internal:
                    raise PermanentExecutionError("Invalid public comment")
                handler = notifications.notify_customer_reply if event.kind == "customer_reply" else notifications.notify_staff_reply
                (callback or handler)(ticket, event.comment)
            elif event.kind == "status":
                if ticket.status != event.context["status"] or Event.objects.filter(ticket=ticket, kind=event.kind, pk__gt=event.pk).exists():
                    event.status = Event.Status.SUPERSEDED
                else:
                    notifications.notify_ticket_status_changed(ticket, event.context["old_status"], event_id=event.pk)
            elif event.kind == "assigned":
                if ticket.assignee_id != event.context["assignee_id"] or Event.objects.filter(ticket=ticket, kind=event.kind, pk__gt=event.pk).exists():
                    event.status = Event.Status.SUPERSEDED
                else:
                    notifications.notify_ticket_assigned(ticket, event.context["old_assignee_id"], event_id=event.pk)
            elif event.kind in {"sla_escalation","manual_escalation"}:
                from .support_sla import event_current
                current = (event_current(ticket,event.context) if event.kind=="sla_escalation"
                           else ticket.status not in ("resolved","closed") and ticket.escalated_at is not None
                           and ticket.escalated_at.isoformat()==event.context.get("at"))
                if not current:
                    event.status = Event.Status.SUPERSEDED
                else:
                    notifications.notify_escalation(ticket,event.pk,event.context.get("stage","manual"))
            else:
                raise PermanentExecutionError("Unknown event kind")
    except Exception as exc:
        event.error_code = type(exc).__name__[:100]
        event.status = Event.Status.FAILED if permanent_failure(exc) or event.attempts >= event.max_attempts else Event.Status.RETRY
        event.available_at = timezone.now() + retry_delay(event.attempts)
        logger.error("Support notification event %s could not be queued", event.pk)
    else:
        if event.status != Event.Status.SUPERSEDED:
            event.status = Event.Status.QUEUED
        event.error_code = ""
    event.finished_at = timezone.now() if event.status in (Event.Status.QUEUED, Event.Status.SUPERSEDED, Event.Status.FAILED) else None
    event.save(update_fields=["status", "attempts", "available_at", "finished_at", "error_code"])
    return event.status


def attempt_event(event, callback=None):
    # The event was persisted with the domain mutation; a worker can recover
    # even if this opportunistic queue attempt fails or the process exits.
    try:
        return process_event(event.pk, callback)
    except Exception:
        logger.error("Support notification event %s deferred to recovery", event.pk)


def scan_due_events():
    ids = list(Event.objects.filter(status__in=[Event.Status.PENDING, Event.Status.RETRY],
        available_at__lte=timezone.now()).order_by("available_at", "pk").values_list("pk", flat=True)[:100])
    for event_id in ids:
        try:
            process_event(event_id)
        except Event.DoesNotExist:
            continue
        except Exception:
            logger.error("Support notification event %s deferred", event_id)
    return len(ids)


def snapshot():
    counts = {row["status"]: row["total"] for row in Event.objects.values("status").annotate(total=Count("pk"))}
    return {label: counts.get(value, 0) for value, label in Event.Status.choices}


@transaction.atomic
def retry_failed(event_id, user, reason):
    from .intelligence_contracts import fresh_actor
    user=fresh_actor(user)
    if not user.is_superuser:
        raise PermissionDenied
    reason = (reason or "").strip()
    if not reason or len(reason) > 500:
        raise ValidationError("Provide a recovery reason of at most 500 characters.")
    event = Event.objects.select_for_update().get(pk=event_id)
    if event.status != Event.Status.FAILED:
        raise ValidationError("Only exhausted failed notification events can be retried.")
    if event.error_code in PERMANENT_CODES or event.max_attempts > 5 or InternalAuditEvent.objects.filter(
            action="support.notification.retry", target_id=event.ticket.reference, metadata__event_id=event.pk).exists():
        raise ValidationError("Support recovery is not eligible or its lifetime budget is exhausted.")
    if event.attempts >= 10:
        raise ValidationError("Support lifetime attempt budget exhausted.")
    event.status = Event.Status.RETRY
    event.max_attempts = min(event.attempts + 5, 10)
    event.available_at = timezone.now()
    event.finished_at = None
    event.save(update_fields=["status", "max_attempts", "available_at", "finished_at"])
    InternalAuditEvent.objects.create(actor=getattr(user, "employee_profile", None),
        category=InternalAuditEvent.Category.SUPPORT, action="support.notification.retry",
        target_type="support_ticket", target_id=event.ticket.reference,
        summary="Authorized support notification recovery", reason=reason,
        metadata={"event_id": event.pk, "user_id": str(user.pk)})

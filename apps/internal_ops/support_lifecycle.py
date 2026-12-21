"""Support domain transitions. Call inside the ticket/organization transaction."""
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import SupportTicket
from .support_permissions import visible_tickets
from .support_sla import status_changed

FINAL = ("resolved","closed")
ACTIVE = ("open","in_progress","waiting_customer")
TRANSITIONS = {state: set(ACTIVE+FINAL) for state in ACTIVE}
TRANSITIONS.update(resolved={"resolved","closed","open","in_progress"}, closed={"closed"})


def validate_transition(before, after):
    if after not in TRANSITIONS.get(before,set()):
        raise ValidationError("This ticket status transition is not allowed.")


def apply_status(ticket, before, reason=""):
    validate_transition(before,ticket.status)
    now = timezone.now()
    if ticket.status in FINAL:
        if ticket.resolved_at is None:
            ticket.resolved_at = now
        if reason:
            ticket.resolution_reason = reason
    else:
        ticket.resolved_at = None
        ticket.resolution_reason = ""
        if before in FINAL:
            ticket.escalated_at = None
    status_changed(ticket,before,now)


def duplicate_target(actor,ticket,reference):
    reference = reference.strip().upper()
    if not reference:
        return None
    target = visible_tickets(actor).filter(reference=reference,requester_id=ticket.requester_id).first()
    if not target or target.pk == ticket.pk or target.duplicate_of_id:
        raise ValidationError("Choose a different, authorized primary request for this customer.")
    if ticket.duplicate_requests.exists():
        raise ValidationError("A primary request with linked duplicates cannot itself be a duplicate.")
    return target

"""Read-only, scoped Ticket 360 additions; no raw audit metadata."""
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .audit_permissions import known_event_condition, project_events, summary_rows, visible_audit_events
from .intelligence_contracts import fresh_actor
from .intelligence_people import FINAL, first_public_staff_reply
from .models import InternalAuditEvent
from .support_permissions import visible_tickets
from .support_sla import ticket_clocks


def ticket_context(user, ticket):
    actor = fresh_actor(user)
    scope = visible_tickets(actor)
    current = get_object_or_404(scope.annotate(first_reply=first_public_staff_reply()).only(
        "created_at", "resolved_at", "updated_at", "status", "due_at", "requester_id"), pk=ticket.pk)
    related = list(scope.filter(requester_id=current.requester_id).exclude(pk=current.pk)
                   .order_by("-updated_at", "-pk").values("reference","category","status","updated_at")[:8])
    events = visible_audit_events(actor, InternalAuditEvent.objects.filter(
        category="support", target_type="support_ticket", target_id=ticket.reference
    ).filter(known_event_condition()).exclude(action="internal.ticket.view"))
    activity = project_events(summary_rows(events).order_by("-created_at","-pk")[:12], include_metadata=False)
    now = timezone.now()
    first = current.first_reply
    response_hours = round((first-current.created_at).total_seconds()/3600, 1) if first and current.created_at <= first <= now else None
    resolved = current.resolved_at
    resolution_hours = round((resolved-current.created_at).total_seconds()/3600, 1) if current.status in FINAL and resolved and current.created_at <= resolved <= now else None
    return dict(related_tickets=related, ticket_activity=activity, sla_clocks=ticket_clocks(ticket), response_hours=response_hours,
                resolution_hours=resolution_hours, is_overdue=bool(current.status not in FINAL and current.due_at and current.due_at < now))

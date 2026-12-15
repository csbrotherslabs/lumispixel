import logging

from django.conf import settings
from django.utils.html import escape

from apps.notifications.models import Notification
from apps.notifications.services import notify_user

from .models import EmployeeProfile
from .support_permissions import can_access_ticket, eligible_assignees


logger = logging.getLogger(__name__)


def _base_url():
    return (getattr(settings, "PUBLIC_BASE_URL", "") or "https://lumispixel.com").rstrip("/")


def _customer_ticket_url(ticket):
    return f"{_base_url()}/resources/help-center/tickets/{ticket.reference}/"


def _internal_ticket_url(ticket):
    return f"{_base_url()}/internal/tickets/{ticket.reference}/"


def _support_profiles(ticket):
    if ticket.assignee and can_access_ticket(ticket.assignee.user, ticket):
        return [ticket.assignee]
    # Unassigned or deactivated owners fall back to central support.
    return [profile for profile in eligible_assignees().filter(department__code="customer-support")
            if can_access_ticket(profile.user, ticket)]


def _support_recipients(ticket):
    return [profile.user.email for profile in _support_profiles(ticket) if profile.user.email]


def _notify_internal(ticket, *, title, message, profiles=None):
    profiles = profiles if profiles is not None else _support_profiles(ticket)
    for profile in profiles:
        notify_user(
            recipient=profile.user,
            category=Notification.Category.MESSAGE,
            title=title,
            message=message,
            action_url=f"/internal/tickets/{ticket.reference}/",
            action_label="Open ticket",
            metadata={"support_ticket_reference": ticket.reference, "internal_support": True},
        )


def _send(subject, plain_body, html_body, recipients, *, event_key):
    from apps.notifications.email_delivery import queue_transactional_email
    from django.db import transaction
    recipients = [email for email in dict.fromkeys(recipients or []) if email]
    if not recipients:
        return False
    with transaction.atomic():
        for recipient in recipients:
            queue_transactional_email(event_key=event_key, subject=subject,
                plain_body=plain_body, html_body=html_body, recipients=[recipient])
    return True


def _html(title, intro, ticket, cta_label, cta_url, message_text=""):
    from django.template.loader import render_to_string
    return render_to_string("email/support_notification.html", {
        "title": title, "intro": intro, "reference": ticket.reference,
        "ticket_subject": "Support request", "cta_label": cta_label,
        "cta_url": cta_url, "message_text": message_text,
    })


def notify_ticket_created(ticket):
    customer_subject = f"[{ticket.reference}] We received your LumisPixel support request"
    customer_plain = (
        f"We received your support request {ticket.reference}: Support request.\n\n"
        f"View your ticket: {_customer_ticket_url(ticket)}"
    )
    _send(
        customer_subject,
        customer_plain,
        _html(
            "We received your support request",
            "Your ticket has been created and routed to LumisPixel Support.",
            ticket,
            "View support ticket",
            _customer_ticket_url(ticket),
        ),
        [ticket.requester.email],
        event_key=f'support.created.customer:{ticket.pk}',
    )

    support_profiles = _support_profiles(ticket)
    support_subject = f"New support ticket {ticket.reference}: Support request"
    support_plain = (
        f"New support request {ticket.reference}.\n"
        f"Category: {ticket.get_category_display()}\n\n"
        f"Open ticket: {_internal_ticket_url(ticket)}"
    )
    _send(
        support_subject,
        support_plain,
        _html(
            "New support ticket",
            "A customer submitted a new support request.",
            ticket,
            "Open in LumisPixel Internal",
            _internal_ticket_url(ticket),
            "",
        ),
        [profile.user.email for profile in support_profiles if profile.user.email],
        event_key=f'support.created.staff:{ticket.pk}',
    )
    _notify_internal(
        ticket,
        title=f"New support ticket {ticket.reference}",
        message="A new request is awaiting review.",
        profiles=support_profiles,
    )


def notify_customer_reply(ticket, comment):
    support_profiles = _support_profiles(ticket)
    subject = f"Customer replied to {ticket.reference}: Support request"
    plain = (
        f"A customer replied to ticket {ticket.reference}.\n\n"
        f"Open ticket: {_internal_ticket_url(ticket)}"
    )
    _send(
        subject,
        plain,
        _html(
            "Customer replied",
            "A customer sent a new reply on this support ticket.",
            ticket,
            "Open in LumisPixel Internal",
            _internal_ticket_url(ticket),
            "",
        ),
        [profile.user.email for profile in support_profiles if profile.user.email],
        event_key=f'support.reply.customer:{comment.pk}',
    )
    _notify_internal(
        ticket,
        title=f"Customer replied to {ticket.reference}",
        message="A customer reply is available.",
        profiles=support_profiles,
    )


def notify_staff_reply(ticket, comment):
    subject = f"[{ticket.reference}] LumisPixel Support replied"
    plain = (
        f"LumisPixel Support replied to your ticket {ticket.reference}.\n\n"
        f"View ticket: {_customer_ticket_url(ticket)}"
    )
    _send(
        subject,
        plain,
        _html(
            "LumisPixel Support replied",
            "There is a new message in your support conversation.",
            ticket,
            "View support ticket",
            _customer_ticket_url(ticket),
            "",
        ),
        [ticket.requester.email],
        event_key=f'support.reply.staff:{comment.pk}',
    )

    notify_user(recipient=ticket.requester, category=Notification.Category.MESSAGE,
        title=f"LumisPixel Support replied to {ticket.reference}", message="A new reply is available.",
        action_url=f"/resources/help-center/tickets/{ticket.reference}/", action_label="View request",
        metadata={"support_ticket_reference": ticket.reference})


def notify_ticket_status_changed(ticket, old_status, *, event_id=None):
    if old_status == ticket.status:
        return
    subject = f"[{ticket.reference}] Ticket status updated to {ticket.get_status_display()}"
    plain = (
        f"Your LumisPixel support ticket {ticket.reference} is now {ticket.get_status_display()}.\n\n"
        f"View ticket: {_customer_ticket_url(ticket)}"
    )
    _send(
        subject,
        plain,
        _html(
            "Support ticket status updated",
            f"Your ticket status changed to {ticket.get_status_display()}.",
            ticket,
            "View support ticket",
            _customer_ticket_url(ticket),
        ),
        [ticket.requester.email],
        event_key=f'support.status.event:{event_id}' if event_id else f'support.status:{ticket.pk}:{ticket.status}:{ticket.updated_at.isoformat()}',
    )


def notify_ticket_assigned(ticket, old_assignee_id, *, event_id=None):
    if ticket.assignee_id == old_assignee_id or not ticket.assignee or not can_access_ticket(ticket.assignee.user, ticket):
        return
    subject = f"Assigned support ticket {ticket.reference}: Support request"
    plain = f"You have been assigned ticket {ticket.reference}.\n\nOpen ticket: {_internal_ticket_url(ticket)}"
    _send(
        subject,
        plain,
        _html(
            "Support ticket assigned",
            "This ticket is now assigned to you.",
            ticket,
            "Open in LumisPixel Internal",
            _internal_ticket_url(ticket),
        ),
        [ticket.assignee.user.email],
        event_key=f'support.assigned.event:{event_id}' if event_id else f'support.assigned:{ticket.pk}:{ticket.assignee_id}:{ticket.updated_at.isoformat()}',
    )
    _notify_internal(
        ticket,
        title=f"Ticket {ticket.reference} assigned to you",
        message="Open your assigned support request.",
        profiles=[ticket.assignee],
    )


def notify_escalation(ticket, event_id, stage):
    """Only currently authorized, eligible internal recipients; no customer content."""
    from .support_permissions import manages_support
    profiles = {p.pk:p for p in _support_profiles(ticket) if can_access_ticket(p.user,ticket)}
    # Central support retains the existing global management grant.
    for profile in eligible_assignees().filter(department__code="customer-support"):
        if manages_support(profile.user):
            profiles[profile.pk] = profile
    if not profiles:
        raise ValueError("No eligible escalation recipient")
    title = {"warning":"Approaching support SLA deadline","breach":"Support SLA deadline breached","manual":"Support request escalated"}[stage]
    _notify_internal(ticket,title=title,message="An authorized support request requires review.",profiles=list(profiles.values()))
    _send(title, "Review the support request: "+_internal_ticket_url(ticket),
          _html(title,"An authorized request requires review.",ticket,"Open ticket",_internal_ticket_url(ticket)),
          [p.user.email for p in profiles.values() if p.user.email],event_key=f"support.escalation:{event_id}")

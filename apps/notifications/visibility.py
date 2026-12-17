"""Recipient ownership is necessary, but not sufficient for internal notices."""
from django.db.models import Q
from django.db.models.fields.json import KeyTextTransform

from apps.internal_ops.access import can_enter_internal
from apps.internal_ops.approval_permissions import visible_approvals
from apps.internal_ops.record_permissions import visible_system_alerts
from apps.internal_ops.support_permissions import visible_tickets

from .models import Notification


def internal_notice_condition():
    return (Q(action_url__icontains="/internal/") | Q(action_url__iexact="/internal")
            | Q(metadata__has_key="approval_reference") | Q(metadata__has_key="system_alert_key")
            | Q(metadata__has_key="system_alert_id") | Q(metadata__has_key="internal_support"))


def noninternal_notifications(queryset):
    return queryset.exclude(internal_notice_condition())


def visible_notifications(user):
    return _visible_notifications(user, visible_approvals)


def _visible_notifications_for_current(current):
    """Read-only chrome using a fresh identity loaded in this request."""
    from apps.internal_ops.approval_permissions import _visible_approvals_for_current
    return _visible_notifications(current, _visible_approvals_for_current)


def _visible_notifications(user, approval_scope):
    rows = Notification.objects.filter(recipient=user)
    profile = getattr(user, "employee_profile", None)
    if not can_enter_internal(user, profile):
        return noninternal_notifications(rows)
    # Require a current record in the same scoped selector used by its page.
    # Legacy or unclassified internal URLs fail closed, including for admins.
    approvals = approval_scope(user).order_by().values("reference")
    tickets = visible_tickets(user).order_by().values("reference")
    alerts = visible_system_alerts(user, profile).order_by().values("key")
    approval = (Q(action_url__startswith="/internal/approvals/")
                & Q(_approval_ref__in=approvals))
    support = (Q(action_url__startswith="/internal/tickets/")
               & Q(metadata__internal_support=True) & Q(_ticket_ref__in=tickets))
    system = Q(action_url="/internal/system/") & Q(_alert_key__in=alerts)
    return rows.alias(_approval_ref=KeyTextTransform("approval_reference", "metadata"),
        _ticket_ref=KeyTextTransform("support_ticket_reference", "metadata"),
        _alert_key=KeyTextTransform("system_alert_key", "metadata")).filter(
            ~internal_notice_condition() | approval | support | system)

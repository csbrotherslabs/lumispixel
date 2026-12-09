"""Support-specific authorization, separate from general internal workspace access."""
from django.db.models import Q

from .access import Capability, eligible_employee, has_capability
from .approval_permissions import scope_approval_audit
from .record_permissions import scope_employee_system_audit
from .models import EmployeeProfile, SupportTicket


def eligible_profile(profile):
    return eligible_employee(profile)


def manages_support(user):
    return has_capability(user, Capability.SUPPORT_MANAGE)


def visible_tickets(user):
    tickets = SupportTicket.objects.all()
    if manages_support(user):
        return tickets
    profile = getattr(user, "employee_profile", None)
    if not user.is_authenticated or not eligible_profile(profile):
        return tickets.none()
    # Other teams see only cases explicitly assigned to them in their queue.
    return tickets.filter(assignee=profile, queue_id=profile.department_id)


def can_access_ticket(user, ticket):
    if manages_support(user):
        return True
    profile = getattr(user, "employee_profile", None)
    return bool(user.is_authenticated and eligible_profile(profile)
                and ticket.assignee_id == profile.pk and ticket.queue_id == profile.department_id)


def eligible_assignees():
    return EmployeeProfile.objects.filter(status=EmployeeProfile.Status.ACTIVE,
        user__is_active=True, role__is_active=True, department__is_active=True).select_related("user", "role", "department")


def visible_audit_events(user, events):
    events = scope_employee_system_audit(user, scope_approval_audit(user, events))
    if manages_support(user):
        return events
    return events.filter(~Q(target_type="support_ticket") &
                         ~Q(category="support"))

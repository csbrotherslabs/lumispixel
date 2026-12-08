"""Support-specific authorization, separate from general internal workspace access."""
from django.db.models import Q

from .models import EmployeeProfile, SupportTicket


def eligible_profile(profile):
    return bool(profile and profile.can_access_internal and profile.role_id
                and profile.role.is_active and profile.department_id and profile.department.is_active
                and (profile.role.department_id is None or profile.role.department_id == profile.department_id))


def manages_support(user):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, "employee_profile", None)
    return bool(eligible_profile(profile) and
                (profile.department.code == "customer-support" or profile.role.is_executive))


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
    if manages_support(user):
        return events
    return events.filter(~Q(target_type="support_ticket") &
                         ~Q(category="support"))

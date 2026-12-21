"""Personal, read-only cross-studio work summary. Never binds a studio to the request."""
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.clients.models import ClientSession
from apps.notifications.models import Notification
from .access import available_studio_accesses
from .models import ScheduleConstraint, StudioMembership
from .scheduling import studio_timezone
from .studio_urls import studio_url
from .workspace_selection import studio_destination


def pending_invitations(user, now=None):
    now = now or timezone.now()
    return (StudioMembership.objects.filter(
        status=StudioMembership.Status.INVITED, invitation_email__iexact=user.email,
    ).filter(Q(user__isnull=True) | Q(user=user)).filter(
        (Q(invitation_expires_at__gt=now) & ~Q(invitation_token_digest="")) |
        (Q(previous_invitation_expires_at__gt=now) & ~Q(previous_invitation_digest=""))
    ).exclude(studio__user=user))


def professional_allowed(user, accesses, *, pending_invitation=None):
    return bool(user.can_login and user.email_verified and not user.required_password_reset
                and (accesses or (pending_invitations(user).exists()
                                  if pending_invitation is None else pending_invitation)))


def _studio_name(studio):
    return studio.business_name or studio.display_name or "Photography studio"


def _owner_members(access, user):
    return StudioMembership.objects.filter(
        studio=access.studio, user=user, status=StudioMembership.Status.ACTIVE,
    ).values_list("pk", flat=True)


def _personal_bookings(access, user, now, until):
    if not access.allows_view("bookings"):
        return ClientSession.objects.none()
    qs = ClientSession.objects.filter(
        photographer=access.studio, client__photographer=access.studio,
        event_kind=ClientSession.EventKind.BOOKING,
        status__in=(ClientSession.Status.TENTATIVE, ClientSession.Status.CONFIRMED),
        starts_at__gte=now, starts_at__lt=until,
    )
    if access.membership is not None:
        return qs.filter(assigned_members=access.membership)
    # Existing scheduling convention: unassigned bookings belong to the owner.
    return qs.filter(Q(assigned_members__isnull=True) |
                     Q(assigned_members__in=_owner_members(access, user))).distinct()


def _personal_editing(access, user, now, until):
    if not access.allows_view("schedule"):
        return ScheduleConstraint.objects.none()
    qs = ScheduleConstraint.objects.filter(
        studio=access.studio, kind=ScheduleConstraint.Kind.EDITING,
        ends_at__gt=now, starts_at__lt=until,
    )
    if access.membership is not None:
        return qs.filter(assigned_members=access.membership)
    return qs.filter(Q(assigned_members__in=_owner_members(access, user)) |
                     Q(assigned_members__isnull=True, entire_team=False, created_by=user)).distinct()


@login_required
@require_GET
@never_cache
def professional_dashboard(request):
    user = request.user
    if not user.can_login or user.required_password_reset:
        raise PermissionDenied
    if not user.email_verified:
        return redirect("accounts:email-verification-required")
    accesses = available_studio_accesses(user)
    now = timezone.now()
    invitations = pending_invitations(user, now)
    if not accesses and not invitations.exists():
        raise PermissionDenied
    # Reuse the same per-request access snapshot for the navigation renderer.
    request.professional_accesses = accesses
    request.professional_dashboard = True
    until = now + timedelta(days=30)
    studios, shoots, editing = [], [], []
    shoot_count = editing_count = 0
    for access in accesses:
        studio = access.studio
        member = access.membership
        name = _studio_name(studio)
        zone = studio_timezone(studio)
        studios.append({
            "name": name,
            "role": (member.access_role.name if member.access_role_id else member.get_role_display()) if member else "Owner",
            "url": studio_destination(access),
            "availability": member.get_availability_display() if member else "Not configured",
        })
        bookings = _personal_bookings(access, user, now, until)
        shoot_count += bookings.count()
        for row in bookings.order_by("starts_at", "pk").values(
            "pk", "event_title", "session_type", "starts_at", "status", "location",
        )[:8]:
            shoots.append({
                "title": row["event_title"] or row["session_type"] or "Photography session",
                "studio": name, "starts_at": row["starts_at"],
                "local_start": timezone.localtime(row["starts_at"], zone),
                "zone": str(zone), "status": ClientSession.Status(row["status"]).label,
                "location": row["location"],
                "url": studio_url(studio, "photographer_workspace:booking_detail", kwargs={"pk": row["pk"]}),
            })
        constraints = _personal_editing(access, user, now, until)
        editing_count += constraints.count()
        for row in constraints.order_by("starts_at", "pk").values("title", "starts_at")[:8]:
            editing.append({
                "title": row["title"], "studio": name, "starts_at": row["starts_at"],
                "local_start": timezone.localtime(row["starts_at"], zone), "zone": str(zone),
            })
    invitation_count = invitations.count()
    invitation_rows = [
        {"studio": _studio_name(member.studio), "role": member.get_role_display()}
        for member in invitations.select_related("studio").order_by("-invitation_sent_at", "pk")[:8]
    ]
    response = render(request, "photographer_workspace/professional_dashboard.html", {
        "studios": studios, "shoots": sorted(shoots, key=lambda row: row["starts_at"])[:8],
        "editing": sorted(editing, key=lambda row: row["starts_at"])[:8],
        "invitations": invitation_rows, "invitation_count": invitation_count,
        "shoot_count": shoot_count, "editing_count": editing_count,
        "unread_count": Notification.objects.filter(recipient=user, is_read=False).count(),
        "first_name": user.first_name or "photographer",
    })
    return response

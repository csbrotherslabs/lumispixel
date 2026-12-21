"""Account-level current assignments, sourced from each authorized studio."""
from django.contrib import messages
from django.core.paginator import Paginator
from urllib.parse import urlencode
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.clients.models import ClientSession, MiniSession
from apps.galleries.models import Gallery
from .access import available_studio_accesses
from .assignment_events import preferences
from .models import ProfessionalNotificationPreference, ScheduleConstraint
from .personal_availability import person_resource
from .professional import pending_invitations, _studio_name
from .studio_urls import studio_url

FILTERS = ("all", "bookings", "galleries", "editing", "mini")


def assignment_rows(user, accesses, selected, kind):
    rows = []
    for access in accesses:
        studio = access.studio
        if selected not in ("all", str(studio.pk)):
            continue
        name = _studio_name(studio)
        if kind in ("all", "bookings") and access.allows_view("bookings"):
            qs = ClientSession.objects.filter(photographer=studio, client__photographer=studio).filter(
                person_resource(user.pk, "photographer")).distinct().order_by("-starts_at", "-pk")
            for item in qs.values("pk", "event_title", "session_type", "status", "starts_at")[:100]:
                rows.append(dict(title=item["event_title"] or item["session_type"], studio=name,
                    kind="Booking", status=ClientSession.Status(item["status"]).label,
                    date=item["starts_at"], url=studio_url(studio, "photographer_workspace:booking_detail", kwargs={"pk": item["pk"]})))
        if kind in ("all", "galleries") and access.allows_view("galleries"):
            qs = Gallery.objects.for_photographer(studio).filter(deleted_at__isnull=True,
                assigned_members__user=user, assigned_members__studio=studio, assigned_members__status="active"
                ).distinct().order_by("-updated_at", "-pk")
            for item in qs.values("pk", "name", "status", "updated_at")[:100]:
                rows.append(dict(title=item["name"], studio=name, kind="Gallery",
                    status=Gallery.Status(item["status"]).label, date=item["updated_at"],
                    url=studio_url(studio, "photographer_workspace:gallery_workspace", kwargs={"pk": item["pk"]})))
        if access.allows_view("schedule"):
            if kind in ("all", "editing"):
                qs = ScheduleConstraint.objects.filter(studio=studio, kind=ScheduleConstraint.Kind.EDITING).filter(
                    person_resource(user.pk, "studio")).distinct().order_by("-starts_at", "-pk")
                for item in qs.values("title", "starts_at", "ends_at")[:100]:
                    rows.append(dict(title=item["title"], studio=name, kind="Editing",
                        status="Elapsed" if item["ends_at"] <= timezone.now() else "Scheduled", date=item["starts_at"],
                        url=studio_url(studio, "photographer_workspace:schedule")))
            if kind in ("all", "mini"):
                qs = MiniSession.objects.filter(photographer=studio).filter(person_resource(user.pk, "photographer")).distinct().order_by("-starts_at", "-pk")
                for item in qs.values("name", "status", "starts_at")[:100]:
                    rows.append(dict(title=item["name"], studio=name, kind="Mini-session",
                        status=MiniSession.Status(item["status"]).label, date=item["starts_at"],
                        url=studio_url(studio, "photographer_workspace:schedule")))
    return sorted(rows, key=lambda row: row["date"], reverse=True)


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def professional_assignments(request):
    user = request.user
    if not user.can_login or user.required_password_reset:
        raise PermissionDenied
    if not user.email_verified:
        return redirect("accounts:email-verification-required")
    accesses = available_studio_accesses(user)
    if not accesses and not pending_invitations(user).exists():
        raise PermissionDenied
    request.professional_accesses = accesses
    request.professional_dashboard = True
    if request.method == "POST":
        if request.POST.get("action") != "save_preferences":
            return render(request, "photographer_workspace/workspace_unavailable.html", status=400)
        ProfessionalNotificationPreference.objects.update_or_create(user=user, defaults={
            "in_app": request.POST.get("in_app") == "on", "email": request.POST.get("email") == "on"})
        messages.success(request, "Assignment notification preferences saved.")
        return redirect("accounts:professional-assignments")
    selected, kind = request.GET.get("studio", "all"), request.GET.get("kind", "all")
    if selected not in {"all", *(str(a.studio.pk) for a in accesses)} or kind not in FILTERS:
        raise Http404
    # Search the authorized, bounded recent-work collection, not studio-wide data.
    rows = assignment_rows(user, accesses, selected, kind)
    search = request.GET.get("q", "").strip()[:180]
    status = request.GET.get("status", "")[:120]
    statuses = sorted({row["status"] for row in rows})
    if search:
        term = search.casefold()
        rows = [row for row in rows if term in (row["title"] or "").casefold()
                or term in row["studio"].casefold()]
    if status:
        rows = [row for row in rows if row["status"] == status]
    page = Paginator(rows, 15).get_page(request.GET.get("page", 1))
    filters = urlencode({"studio": selected, "kind": kind, "q": search, "status": status})
    in_app, email = preferences(user)
    return render(request, "photographer_workspace/professional_assignments.html", {
        "rows": page.object_list, "page": page, "result_count": len(rows),
        "search": search, "status": status, "statuses": statuses, "filter_query": filters,
        "studios": [{"id": str(a.studio.pk), "name": _studio_name(a.studio)} for a in accesses],
        "selected": selected, "kind": kind, "in_app": in_app, "email": email,
    })

"""Personal calendar and availability; never binds an active studio."""
from calendar import monthrange
from urllib.parse import urlencode
from datetime import date, datetime, time, timedelta, timezone as utc
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.clients.models import ClientSession, MiniSession
from .access import available_studio_accesses
from .models import PersonalAvailability, PersonalScheduleBlock, ScheduleConstraint
from .personal_availability import DAYS, busy_bookings, lock_people, personal_zone, person_resource
from .professional import _studio_name
from .studio_urls import studio_url

PALETTE = ("blue", "violet", "teal", "amber", "rose", "slate")


from .schedule_time import wall_time


def _interval(start, duration):
    start = start.astimezone(utc.utc)
    return start, start + timedelta(minutes=duration)


def _event(title, start, end, name, color, kind, *, url="", block=None):
    return {"title": title, "start": start, "end": end, "studio": name,
            "color": color, "kind": kind, "url": url, "block": block}


def calendar_events(user, accesses, start, end, selected="all"):
    events = []
    if selected in ("all", "personal"):
        for item in PersonalScheduleBlock.objects.filter(user=user, starts_at__lt=end, ends_at__gt=start):
            events.append(_event(item.title, item.starts_at, item.ends_at, "Personal",
                                 "personal", item.get_kind_display(), block=item.pk))
    for i, access in enumerate(accesses):
        studio = access.studio
        if selected not in ("all", str(studio.pk)):
            continue
        name, color = _studio_name(studio), PALETTE[i % len(PALETTE)]
        if access.allows_view("bookings"):
            bookings = ClientSession.objects.filter(
                person_resource(user.pk, "photographer"), photographer=studio,
                client__photographer=studio, starts_at__lt=end,
            ).exclude(status=ClientSession.Status.CANCELLED).distinct()
            for row in bookings.values("pk", "event_title", "session_type", "event_kind", "starts_at", "duration_minutes").iterator():
                a, b = _interval(row["starts_at"], row["duration_minutes"])
                if b > start:
                    events.append(_event(row["event_title"] or row["session_type"] or "Booking", a, b, name, color,
                        ClientSession.EventKind(row["event_kind"]).label,
                        url=studio_url(studio, "photographer_workspace:booking_detail", kwargs={"pk": row["pk"]})))
        if access.allows_view("schedule"):
            minis = MiniSession.objects.filter(person_resource(user.pk, "photographer"), photographer=studio,
                starts_at__lt=end).exclude(status=MiniSession.Status.CANCELLED).distinct()
            for row in minis.iterator():
                a, b = _interval(row.starts_at, row.duration_minutes)
                if b > start:
                    events.append(_event(row.name, a, b, name, color, "Mini-session",
                                         url=studio_url(studio, "photographer_workspace:schedule")))
            constraints = ScheduleConstraint.objects.filter(studio=studio, starts_at__lt=end, ends_at__gt=start)
            constraints = constraints.filter(person_resource(user.pk, "studio") | Q(entire_team=True)).distinct()
            for row in constraints.values("title", "starts_at", "ends_at", "kind").iterator():
                events.append(_event(row["title"], row["starts_at"], row["ends_at"], name, color,
                                     ScheduleConstraint.Kind(row["kind"]).label))
    return sorted(events, key=lambda item: (item["start"], item["end"], item["title"]))


def _save_hours(user, data):
    name = data.get("timezone_name", "").strip()
    if not name or len(name) > 64:
        raise ValueError("Enter an IANA timezone, such as America/Chicago.")
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Enter a valid IANA timezone, such as America/Chicago.") from None
    days = data.getlist("working_days")
    if set(days) - set(DAYS):
        raise ValueError("Choose valid working days.")
    raw_start, raw_end = data.get("working_hours_start", ""), data.get("working_hours_end", "")
    a, b = time.fromisoformat(raw_start) if raw_start else None, time.fromisoformat(raw_end) if raw_end else None
    if bool(a) != bool(b) or (a and (a.tzinfo or b.tzinfo or a >= b)):
        raise ValueError("Set both working hours with the end after the start, or leave both blank.")
    PersonalAvailability.objects.update_or_create(user=user, defaults={
        "timezone_name": name, "working_days": [d for d in DAYS if d in days],
        "working_hours_start": a, "working_hours_end": b,
    })


def _save_block(user, data, zone, *, existing=None):
    kind = data.get("kind", "")
    title = data.get("title", "").strip()
    if kind not in PersonalScheduleBlock.Kind.values or not title or len(title) > 180:
        raise ValueError("Choose a type and enter a title of up to 180 characters.")
    a, b = wall_time(data.get("starts_at", ""), zone), wall_time(data.get("ends_at", ""), zone)
    if b <= a:
        raise ValueError("End must be after start.")
    blocking = kind != PersonalScheduleBlock.Kind.EDITING or data.get("blocks_booking") == "on"
    if blocking and busy_bookings(user.pk, a, b):
        raise ValueError("This block overlaps an existing assignment. Change the time first.")
    values = {"kind": kind, "title": title, "starts_at": a, "ends_at": b, "blocks_booking": blocking}
    if existing is None:
        PersonalScheduleBlock.objects.create(user=user, **values)
    else:
        for field, value in values.items():
            setattr(existing, field, value)
        existing.save()


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def professional_schedule(request):
    user = request.user
    if not user.can_login or user.required_password_reset:
        raise PermissionDenied
    if not user.email_verified:
        return redirect("accounts:email-verification-required")
    accesses = available_studio_accesses(user)
    if not accesses:
        raise PermissionDenied
    request.professional_accesses = accesses
    request.professional_dashboard = True
    settings = PersonalAvailability.objects.filter(user=user).first()
    zone = personal_zone(settings)
    error = ""
    action = ""
    view = request.GET.get("view", "week")
    if view not in {"month", "week", "list"}:
        raise Http404
    selected = request.GET.get("studio", "all")
    if selected not in {"all", "personal", *(str(a.studio.pk) for a in accesses)}:
        raise Http404
    if request.method == "POST":
        try:
            with transaction.atomic():
                lock_people([user.pk])
                # Read the timezone after taking the same account lock as other writers.
                zone = personal_zone(PersonalAvailability.objects.filter(user=user).first())
                action = request.POST.get("action")
                if action == "save_hours":
                    _save_hours(user, request.POST)
                elif action == "create_block":
                    _save_block(user, request.POST, zone)
                elif action in ("delete_block", "edit_block"):
                    try:
                        pk = int(request.POST.get("block_id", ""))
                        if not 0 < pk <= 9223372036854775807:
                            raise ValueError
                    except (TypeError, ValueError):
                        raise Http404 from None
                    block = get_object_or_404(PersonalScheduleBlock, pk=pk, user=user)
                    if action == "delete_block":
                        block.delete()
                    else:
                        _save_block(user, request.POST, zone, existing=block)
                else:
                    raise ValueError("Choose a supported action.")
            messages.success(request, "Your personal availability was updated.")
            query = {key: request.GET[key] for key in ("date", "studio", "view") if key in request.GET}
            destination = reverse("accounts:professional-schedule")
            return redirect(destination + ("?" + urlencode(query) if query else ""))
        except (ValueError, OverflowError) as exc:
            error = str(exc) or "Enter valid availability details."
    today = timezone.localdate(timezone.now(), zone)
    try:
        selected_date = date.fromisoformat(request.GET.get("date", today.isoformat()))
        if not 1900 <= selected_date.year <= 2100:
            raise ValueError
    except ValueError:
        selected_date = today
    monday = selected_date - timedelta(days=selected_date.weekday())
    next_week = monday + timedelta(days=7)
    first_month = selected_date.replace(day=1)
    last_month = selected_date.replace(day=monthrange(selected_date.year, selected_date.month)[1])
    if view == "month":
        range_start = first_month - timedelta(days=first_month.weekday())
        range_end = last_month + timedelta(days=7 - last_month.weekday())
        previous = (first_month - timedelta(days=1)).replace(day=1)
        following = last_month + timedelta(days=1)
    else:
        range_start, range_end = monday, next_week
        previous, following = monday - timedelta(days=7), next_week
    start = datetime.combine(range_start, time.min, tzinfo=zone).astimezone(utc.utc)
    end = datetime.combine(range_end, time.min, tzinfo=zone).astimezone(utc.utc)
    events = calendar_events(user, accesses, start, end, selected)
    days = []
    for i in range((range_end - range_start).days):
        day = range_start + timedelta(days=i)
        a = datetime.combine(day, time.min, tzinfo=zone).astimezone(utc.utc)
        b = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(utc.utc)
        items = []
        for item in events:
            if item["start"] < b and item["end"] > a:
                items.append(dict(item, local_start=max(item["start"], a).astimezone(zone),
                    local_end=min(item["end"], b).astimezone(zone),
                    continues=item["start"] < a or item["end"] > b))
        days.append({"date": day, "today": day == today, "in_month": day.month == selected_date.month, "events": items})
    edit = None
    if request.GET.get("edit"):
        try:
            pk = int(request.GET["edit"])
            if not 0 < pk <= 9223372036854775807:
                raise ValueError
        except ValueError:
            raise Http404 from None
        item = get_object_or_404(PersonalScheduleBlock, pk=pk, user=user)
        edit = {"pk": item.pk, "title": item.title, "kind": item.kind, "blocking": item.blocks_booking,
                "start": item.starts_at.astimezone(zone).strftime("%Y-%m-%dT%H:%M"),
                "end": item.ends_at.astimezone(zone).strftime("%Y-%m-%dT%H:%M")}
    # Drawer forms use the same validated mutation paths; retain user input on errors.
    drawer = ""
    hours = {"timezone": str(zone), "days": settings.working_days if settings else [],
             "start": settings.working_hours_start.strftime("%H:%M") if settings and settings.working_hours_start else "",
             "end": settings.working_hours_end.strftime("%H:%M") if settings and settings.working_hours_end else ""}
    if error and action == "save_hours":
        hours = {"timezone": request.POST.get("timezone_name", ""), "days": request.POST.getlist("working_days"),
                 "start": request.POST.get("working_hours_start", ""), "end": request.POST.get("working_hours_end", "")}
        drawer = "availability"
    if error and action in {"create_block", "edit_block"}:
        edit = {"pk": block.pk if action == "edit_block" else None, "title": request.POST.get("title", ""),
                "kind": request.POST.get("kind", ""), "start": request.POST.get("starts_at", ""),
                "end": request.POST.get("ends_at", ""), "blocking": request.POST.get("blocks_booking") == "on"}
        drawer = "block-form"
    elif not drawer and edit:
        drawer = "block-form"
    elif not drawer and request.GET.get("new"):
        try:
            new_date = date.fromisoformat(request.GET["new"])
            if not range_start <= new_date < range_end:
                raise ValueError
        except ValueError:
            raise Http404 from None
        edit = {"start": new_date.isoformat() + "T09:00", "end": new_date.isoformat() + "T10:00"}
        drawer = "block-form"
    return render(request, "photographer_workspace/professional_schedule.html", {
        "days": days, "monday": monday, "sunday": next_week - timedelta(days=1),
        "previous": previous.isoformat(), "next": following.isoformat(),
        "view": view, "selected_date": selected_date.isoformat(), "month": first_month,
        "hours": hours, "drawer": drawer,
        "today": today.isoformat(), "zone": str(zone), "selected": selected,
        "studios": [{"id": str(a.studio.pk), "name": _studio_name(a.studio), "color": PALETTE[i % len(PALETTE)]}
                    for i, a in enumerate(accesses)],
        "settings": settings, "weekdays": [(d, d.title()) for d in DAYS], "kinds": PersonalScheduleBlock.Kind.choices,
        "edit": edit, "error": error, "event_count": len(events),
    }, status=400 if error else 200)

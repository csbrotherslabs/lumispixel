"""Private free/busy computation shared by personal and studio scheduling.

No external studio objects, titles, user IDs or reasons are returned to a
studio caller. Account locks serialize cooperating scheduling writers across
studios, including the empty-slot case.
"""
from datetime import datetime, time, timedelta, timezone as utc
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import connection
from django.db.models import F, Q
from django.utils import timezone

from apps.accounts.models import User
from apps.clients.models import ClientSession, MiniSession
from .models import PersonalAvailability, PersonalScheduleBlock, ScheduleConstraint, StudioMembership

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def lock_people(user_ids):
    # Must be called in the enclosing write transaction, after any studio lock.
    # A stable order prevents competing multi-person bookings taking opposite locks.
    people = User.objects.filter(pk__in=set(user_ids)).order_by("pk")
    # PostgreSQL NO KEY UPDATE avoids blocking unrelated foreign-key inserts.
    people = people.select_for_update(no_key=connection.features.has_select_for_no_key_update)
    list(people.values_list("pk", flat=True))


def personal_zone(settings):
    try:
        return ZoneInfo(settings.timezone_name) if settings and settings.timezone_name else timezone.get_default_timezone()
    except (ValueError, ZoneInfoNotFoundError):
        return timezone.get_default_timezone()


def personal_hours_ok(settings, start, end):
    if not settings:
        return True
    zone = personal_zone(settings)
    start, end = start.astimezone(zone), end.astimezone(zone)
    # The interval is half-open, so an event ending at midnight belongs to the prior day.
    last = (end.astimezone(utc.utc) - timedelta(microseconds=1)).astimezone(zone)
    if settings.working_days:
        day = start.date()
        while day <= last.date():
            if DAYS[day.weekday()] not in settings.working_days:
                return False
            day += timedelta(days=1)
    if settings.working_hours_start is not None or settings.working_hours_end is not None:
        if start.date() != end.date():
            return False
        if settings.working_hours_start is not None and start.time() < settings.working_hours_start:
            return False
        if settings.working_hours_end is not None and end.time() > settings.working_hours_end:
            return False
    return True


def reactivation_conflicts(member):
    """Prevent restoring an assignment that would double-book an account.
    Caller holds the studio lock and the person's account lock.
    """
    now = timezone.now()
    for model in (ClientSession, MiniSession):
        qs = model.objects.filter(photographer_id=member.studio_id, assigned_members=member).exclude(status="cancelled")
        for row in qs.iterator():
            start = row.starts_at.astimezone(utc.utc)
            end = start + timedelta(minutes=row.duration_minutes)
            if end > now and external_busy({member.user_id}, start, end, studio_id=member.studio_id):
                return True
    return False


def person_resource(user_id, studio_field):
    """Same-studio active membership, or an unassigned event in one's own studio."""
    return (Q(assigned_members__user_id=user_id, assigned_members__status=StudioMembership.Status.ACTIVE,
              assigned_members__studio_id=F(studio_field + "_id")) |
            Q(**{studio_field + "__user_id": user_id, "assigned_members__isnull": True}))


def _booking_intervals(user_id, start, end, *, exclude_studio=None):
    bookings = ClientSession.objects.exclude(status=ClientSession.Status.CANCELLED).filter(
        person_resource(user_id, "photographer"), starts_at__lt=end,
        client__photographer_id=F("photographer_id"),
    )
    minis = MiniSession.objects.exclude(status=MiniSession.Status.CANCELLED).filter(
        person_resource(user_id, "photographer"), starts_at__lt=end,
    )
    if exclude_studio is not None:
        bookings = bookings.exclude(photographer_id=exclude_studio)
        minis = minis.exclude(photographer_id=exclude_studio)
    for at, duration in bookings.values_list("starts_at", "duration_minutes").distinct().iterator():
        finish = at + timedelta(minutes=duration)
        if finish > start:
            yield (max(start, at), min(end, finish))
    for at, count, duration, gap in minis.values_list(
            "starts_at", "slot_count", "slot_duration_minutes", "buffer_minutes").distinct().iterator():
        finish = at + timedelta(minutes=count * duration + max(0, count - 1) * gap)
        if finish > start:
            yield (max(start, at), min(end, finish))


def busy_bookings(user_id, start, end, *, exclude_studio=None):
    return next(_booking_intervals(user_id, start, end, exclude_studio=exclude_studio), None) is not None


def _private_intervals(user_id, start, end, *, studio_id):
    """Internal calculations only. Never serialize foreign intervals to clients."""
    yield from PersonalScheduleBlock.objects.filter(user_id=user_id, blocks_booking=True,
        starts_at__lt=end, ends_at__gt=start).values_list("starts_at", "ends_at")
    yield from _booking_intervals(user_id, start, end, exclude_studio=studio_id)
    yield from ScheduleConstraint.objects.exclude(studio_id=studio_id).filter(
        person_resource(user_id, "studio"), entire_team=False, blocks_booking=True,
        starts_at__lt=end, ends_at__gt=start).values_list("starts_at", "ends_at").distinct()


def _personal_windows(settings, start, end):
    """Account working intervals clipped to UTC bounds, using the same days/hours."""
    if not settings or not (settings.working_days or settings.working_hours_start or settings.working_hours_end):
        return [(start, end)]
    zone = personal_zone(settings)
    day = start.astimezone(zone).date()
    last = end.astimezone(zone).date()
    windows = []
    while day <= last:
        if not settings.working_days or DAYS[day.weekday()] in settings.working_days:
            a = datetime.combine(day, settings.working_hours_start or time.min, zone).astimezone(utc.utc)
            if settings.working_hours_end is None:
                b = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(utc.utc)
            else:
                b = datetime.combine(day, settings.working_hours_end, zone).astimezone(utc.utc)
            a, b = max(start, a), min(end, b)
            if a < b:
                windows.append((a, b))
        day += timedelta(days=1)
    return windows


def capacity_inputs(user_id, start, end, *, studio_id, windows):
    """Reduce configured studio working intervals by account working restrictions.
    Returned values are internal inputs for aggregated capacity metrics only.
    """
    settings = PersonalAvailability.objects.filter(user_id=user_id).first()
    if windows is not None:
        personal = _personal_windows(settings, start, end)
        windows = [(max(a, c), min(b, d)) for a, b in windows for c, d in personal
                   if max(a, c) < min(b, d)]
    return windows, list(_private_intervals(user_id, start, end, studio_id=studio_id))


def external_busy(user_ids, start, end, *, studio_id):
    """Return a generic unavailable flag, never foreign record metadata."""
    settings = {item.user_id: item for item in PersonalAvailability.objects.filter(user_id__in=user_ids)}
    for user_id in user_ids:
        if not personal_hours_ok(settings.get(user_id), start, end):
            return True
        if next(_private_intervals(user_id, start, end, studio_id=studio_id), None) is not None:
            return True
    return False

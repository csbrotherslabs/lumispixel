"""Canonical booking availability and conflict rules for the workspace."""
from datetime import datetime, timedelta, timezone as utc
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import F, Q
from django.utils import timezone

from apps.clients.models import ClientSession, MiniSession
from apps.dashboard.models import ScheduleConstraint, StudioMembership


def studio_timezone(studio):
    """Return the configured studio zone, falling back to Django's zone."""
    try:
        return ZoneInfo(studio.timezone) if studio.timezone else timezone.get_default_timezone()
    except ZoneInfoNotFoundError:
        return timezone.get_default_timezone()


def resource_query(member_ids, studio=None):
    """Bookings with no assignment use the owner resource; members are independent."""
    member_ids = set(member_ids)
    owner_ids = set(StudioMembership.objects.filter(studio=studio, user_id=studio.user_id).values_list("pk", flat=True)) if studio else set()
    query = Q(assigned_members__in=member_ids)
    if not member_ids or member_ids & owner_ids:
        query |= Q(assigned_members__isnull=True) | Q(assigned_members__in=owner_ids)
    return query


def _distinct_pks(queryset):
    """Materialize de-duplicated PKs before applying PostgreSQL row locks.

    PostgreSQL rejects SELECT DISTINCT ... FOR UPDATE. Relationship filters in
    scheduling can multiply rows, so discover the unique target rows first and
    then lock the base-table rows in a second query.
    """
    return list(queryset.values_list("pk", flat=True).distinct())


def conflicting_sessions(*, studio, starts_at, duration_minutes, member_ids=(), exclude_pk=None,
                         lock=False):
    """Return active same-resource bookings whose actual half-open intervals overlap."""
    ends_at = starts_at.astimezone(utc.utc) + timedelta(minutes=duration_minutes)
    queryset = ClientSession.objects.for_photographer(studio).exclude(
        status=ClientSession.Status.CANCELLED
    ).filter(resource_query(member_ids, studio), starts_at__lt=ends_at, client__photographer_id=F("photographer_id"))
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    if lock:
        queryset = ClientSession.objects.filter(pk__in=_distinct_pks(queryset)).select_for_update()
    else:
        queryset = queryset.distinct()
    return [row for row in queryset if row.starts_at + timedelta(minutes=row.duration_minutes) > starts_at]


def conflicting_constraints(*, studio, starts_at, duration_minutes, member_ids=(), lock=False):
    """Return blocking constraints on the same resource using half-open intervals."""
    ends_at = starts_at.astimezone(utc.utc) + timedelta(minutes=duration_minutes)
    member_ids = set(member_ids)
    resource = Q(entire_team=True)
    resource |= resource_query(member_ids, studio)
    queryset = ScheduleConstraint.objects.filter(
        studio=studio, blocks_booking=True, starts_at__lt=ends_at, ends_at__gt=starts_at,
    ).filter(resource)
    if lock:
        return ScheduleConstraint.objects.filter(pk__in=_distinct_pks(queryset)).select_for_update()
    return queryset.distinct()


def availability_for(*, studio, starts_at, duration_minutes, member_ids=(), exclude_pk=None,
                     lock=False, exclude_mini_pk=None):
    """Evaluate persisted working hours and active booking conflicts."""
    if timezone.is_naive(starts_at) or duration_minutes <= 0:
        return {"available": False, "working_hours_ok": False, "conflicts": [],
                "constraint_conflicts": [], "mini_conflicts": [], "private_unavailable": False,
                "error": "Choose a valid interval."}
    if lock:
        from .schedule_mutations import lock_studio
        lock_studio(studio)
    member_ids = set(member_ids)
    members = list(StudioMembership.objects.filter(
        studio=studio, pk__in=member_ids, status=StudioMembership.Status.ACTIVE
    ).select_related("user"))
    from .access import studio_account_eligible
    if len(members) != len(member_ids) or any(not m.user or not studio_account_eligible(m.user) for m in members):
        return {"available": False, "working_hours_ok": False, "conflicts": [], "constraint_conflicts": [],
                "mini_conflicts": [], "private_unavailable": False,
                "error": "Select active photographers from this workspace."}

    if not member_ids:
        members = list(StudioMembership.objects.filter(studio=studio, user_id=studio.user_id,
            status=StudioMembership.Status.ACTIVE))
    from .personal_availability import external_busy, lock_people
    # The explicit assignment, or the implicit owner, is the global resource.
    user_ids = {member.user_id for member in members if member.user_id}
    if not member_ids:
        user_ids.add(studio.user_id)
    if lock:
        lock_people(user_ids)
    start_utc = starts_at.astimezone(utc.utc)
    private_unavailable = external_busy(user_ids, start_utc,
        start_utc + timedelta(minutes=duration_minutes), studio_id=studio.pk)
    working_hours_ok = all(member_working_hours_ok(member, studio, starts_at, duration_minutes) for member in members)
    conflicts = conflicting_sessions(
        studio=studio, starts_at=starts_at, duration_minutes=duration_minutes,
        member_ids=member_ids, exclude_pk=exclude_pk, lock=lock,
    )
    constraints = list(conflicting_constraints(
        studio=studio, starts_at=starts_at, duration_minutes=duration_minutes,
        member_ids=member_ids, lock=lock,
    ))
    ends_at = starts_at.astimezone(utc.utc) + timedelta(minutes=duration_minutes)
    minis = MiniSession.objects.for_photographer(studio).exclude(status=MiniSession.Status.CANCELLED)
    minis = minis.filter(resource_query(member_ids, studio))
    if exclude_mini_pk:
        minis = minis.exclude(pk=exclude_mini_pk)
    minis = minis.filter(starts_at__lt=ends_at)
    if lock:
        minis = MiniSession.objects.filter(pk__in=_distinct_pks(minis)).select_for_update()
    else:
        minis = minis.distinct()
    mini_conflicts = [row for row in minis if row.starts_at + timedelta(minutes=row.duration_minutes) > starts_at]
    return {"available": working_hours_ok and not conflicts and not constraints and not mini_conflicts and not private_unavailable,
            "private_unavailable": private_unavailable,
            "working_hours_ok": working_hours_ok, "conflicts": conflicts,
            "constraint_conflicts": constraints, "mini_conflicts": mini_conflicts}


def member_working_hours_ok(member, studio, starts_at, duration_minutes):
    if member.availability == StudioMembership.Availability.AWAY:
        return False
    try:
        zone = ZoneInfo(member.time_zone) if member.time_zone else studio_timezone(studio)
    except (ValueError, ZoneInfoNotFoundError):
        return False
    from datetime import timezone as utc
    start = starts_at.astimezone(zone)
    end = (starts_at.astimezone(utc.utc) + timedelta(minutes=duration_minutes)).astimezone(zone)
    if member.working_days:
        last = (end.astimezone(utc.utc) - timedelta(microseconds=1)).astimezone(zone).date()
        day = start.date()
        while day <= last:
            if day.strftime("%a").lower() not in {d.lower() for d in member.working_days}:
                return False
            day += timedelta(days=1)
    if member.working_hours_start or member.working_hours_end:
        if start.date() != end.date():
            return False
        if member.working_hours_start and start.time() < member.working_hours_start:
            return False
        if member.working_hours_end and end.time() > member.working_hours_end:
            return False
    return True


def parse_local_datetime(studio, date_value, time_value):
    """Interpret browser wall time in the persisted studio timezone."""
    from .schedule_time import wall_time
    return wall_time(f"{date_value}T{time_value}", studio_timezone(studio))

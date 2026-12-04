"""Read-only operational metrics using the canonical scheduling resources."""
from datetime import datetime, timedelta, timezone as utc
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apps.dashboard.models import ScheduleConstraint, StudioMembership
from apps.dashboard.scheduling import studio_timezone
from apps.clients.models import ClientSession, MiniSession


def resources(event):
    # Preserve the existing scheduler convention: empty assignment means owner.
    return {m.pk for m in event.assigned_members.all()} or {None}


def interval(session):
    start = session.starts_at.astimezone(utc.utc)
    return start, start + timedelta(minutes=session.duration_minutes)


def intersects(a, b):
    return a[0] < b[1] and b[0] < a[1]


def minutes_union(intervals, bounds):
    clipped = sorted((max(a, bounds[0]), min(b, bounds[1])) for a, b in intervals
                     if intersects((a, b), bounds))
    total = 0
    end = bounds[0]
    for a, b in clipped:
        total += max(0, (b - max(a, end)).total_seconds() / 60)
        end = max(end, b)
    return total


def working_windows(member, studio, bounds):
    if not member or not member.working_days or not member.working_hours_start or not member.working_hours_end:
        return None
    if member.working_hours_start >= member.working_hours_end:
        return None
    try:
        zone = ZoneInfo(member.time_zone) if member.time_zone else studio_timezone(studio)
    except (ValueError, ZoneInfoNotFoundError):
        return None
    day = bounds[0].astimezone(zone).date()
    last = bounds[1].astimezone(zone).date()
    windows = []
    while day <= last:
        if ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[day.weekday()] in member.working_days:
            a = datetime.combine(day, member.working_hours_start, zone).astimezone(utc.utc)
            b = datetime.combine(day, member.working_hours_end, zone).astimezone(utc.utc)
            a, b = max(a, bounds[0]), min(b, bounds[1])
            if a < b:
                windows.append((a, b))
        day += timedelta(days=1)
    return windows


def snapshot(studio, day_start, day_end, horizon_end, now):
    bounds = (day_start.astimezone(utc.utc), day_end.astimezone(utc.utc))
    members = list(StudioMembership.objects.filter(studio=studio, status=StudioMembership.Status.ACTIVE,
                        user__isnull=False).select_related("user", "access_role"))
    owner = studio.user
    owner_name = owner.full_name or studio.display_name or owner.email
    active = {m.pk: m for m in members if m.user.can_login}
    names = {pk: m.user.full_name or m.user.email for pk, m in active.items()}
    if owner.can_login:
        names[None] = owner_name
    sessions = list(ClientSession.objects.for_photographer(studio).exclude(
        status=ClientSession.Status.CANCELLED).filter(starts_at__lt=horizon_end)
        .select_related("client").prefetch_related("assigned_members__user"))
    sessions = [s for s in sessions if interval(s)[1] > bounds[0]]
    constraints = list(ScheduleConstraint.objects.filter(studio=studio, blocks_booking=True,
        starts_at__lt=horizon_end, ends_at__gt=day_start).prefetch_related("assigned_members"))
    minis = [m for m in MiniSession.objects.for_photographer(studio).exclude(
        status=MiniSession.Status.CANCELLED).filter(starts_at__lt=horizon_end).prefetch_related("assigned_members")
        if interval(m)[1] > bounds[0]]
    owner_ids = set(StudioMembership.objects.filter(studio=studio, user=owner).values_list("pk", flat=True))
    def canonical(event):
        ids = resources(event)
        return (ids - owner_ids) | ({None} if ids & owner_ids else set())
    assigned = {s.pk: canonical(s) for s in sessions}
    blocks = [(c, canonical(c)) for c in constraints]
    conflicts = set()
    for i, s in enumerate(sessions):
        if s.status == ClientSession.Status.COMPLETED:
            continue
        for other in sessions[i+1:]:
            if other.status != ClientSession.Status.COMPLETED and assigned[s.pk] & assigned[other.pk] and intersects(interval(s), interval(other)):
                conflicts.update((s.pk, other.pk))
        if any((c.entire_team or assigned[s.pk] & ids) and intersects(interval(s), (c.starts_at, c.ends_at)) for c, ids in blocks):
            conflicts.add(s.pk)
    mini_resources = {m.pk: canonical(m) for m in minis}
    mini_conflicts = set()
    for i, mini in enumerate(minis):
        ids = mini_resources[mini.pk]
        for other in minis[i+1:]:
            if ids & mini_resources[other.pk] and intersects(interval(mini), interval(other)):
                mini_conflicts.update((mini.pk, other.pk))
        for session in sessions:
            if session.status != ClientSession.Status.COMPLETED and ids & assigned[session.pk] and intersects(interval(mini), interval(session)):
                conflicts.add(session.pk)
                mini_conflicts.add(mini.pk)
        if any((c.entire_team or ids & resources_) and intersects(interval(mini), (c.starts_at, c.ends_at)) for c, resources_ in blocks):
            mini_conflicts.add(mini.pk)
    rows = []
    for key, member in [(None, None)] + [(pk, m) for pk, m in active.items() if m.user_id != owner.pk]:
        keys = {key} if key is not None else {None} | {pk for pk, m in active.items() if m.user_id == owner.pk}
        events = [s for s in sessions if assigned[s.pk] & keys and intersects(interval(s), bounds)]
        mini_events = [m for m in minis if mini_resources[m.pk] & keys and intersects(interval(m), bounds)]
        intervals = [interval(s) for s in events] + [interval(m) for m in mini_events]
        scheduled = sum((min(b, bounds[1])-max(a, bounds[0])).total_seconds()/60 for a,b in intervals)
        configured = next((m for m in active.values() if m.user_id == owner.pk), None) if key is None else member
        windows = working_windows(configured, studio, bounds)
        blocked = [(c.starts_at, c.ends_at) for c, ids in blocks if c.entire_team or keys & ids]
        from .personal_availability import capacity_inputs, external_busy
        person_id = member.user_id if member else owner.pk
        windows, private_blocks = capacity_inputs(person_id, *bounds, studio_id=studio.pk, windows=windows)
        blocked += private_blocks
        available = None if windows is None else sum((b-a).total_seconds()/60 - minutes_union(blocked,(a,b)) for a,b in windows)
        if configured and configured.availability == StudioMembership.Availability.AWAY:
            available = 0
        used = None if windows is None else sum(minutes_union(intervals + blocked, w)-minutes_union(blocked,w) for w in windows)
        remaining = None if available is None else max(0, available - (used or 0))
        conflict_count = sum(s.pk in conflicts for s in events) + sum(m.pk in mini_conflicts for m in mini_events)
        busy = any(a <= now < b and s.status != ClientSession.Status.COMPLETED for s,(a,b) in zip(events,intervals)) or any(interval(m)[0] <= now < interval(m)[1] for m in mini_events)
        # Check the same account-level free/busy policy as the booking writer.
        # Only the derived boolean is returned to the studio.
        private_busy = external_busy({person_id}, now, now + timedelta(minutes=1), studio_id=studio.pk)
        ready = bool(remaining and (key is not None or owner.can_login) and configured and configured.availability == StudioMembership.Availability.AVAILABLE and not busy and not private_busy and not conflict_count)
        upcoming = sorted((s for s in sessions if assigned[s.pk] & keys and s.status != ClientSession.Status.COMPLETED and interval(s)[1] > now), key=lambda s: s.starts_at)
        current = next((s for s in upcoming if interval(s)[0] <= now < interval(s)[1]), None)
        next_booking = current or (upcoming[0] if upcoming else None)
        name = owner_name if key is None else names[key]
        rows.append(dict(id=key, name=name, initials="".join(p[0] for p in name.split()[:2]).upper(),
            role=(member.access_role.name if member.access_role_id else member.get_role_display()) if member else "Owner", assignment=next_booking.display_title if next_booking else "No upcoming booking",
            assignment_id=next_booking.pk if next_booking else None, assignment_current=bool(current),
            assignment_at=next_booking.starts_at if next_booking else None,
            assigned_shoots=sum(s.event_kind == ClientSession.EventKind.BOOKING for s in events) + len(mini_events),
            scheduled_hours=round(scheduled/60,2), available_hours=None if available is None else round(available/60,2),
            utilization=round(100*scheduled/available) if available else None, overlaps=conflict_count,
            status="Conflict" if conflict_count else "On assignment" if busy else "Unavailable" if private_busy else "Not configured" if available is None else "Available" if ready else "Unavailable",
            tone="danger" if conflict_count else "success" if ready else "neutral", ready=ready, busy=busy))
    return dict(rows=rows, names=names, assigned=assigned, conflicts=conflicts, mini_conflicts=mini_conflicts,
                active_count=int(owner.can_login)+sum(m.user_id != owner.pk for m in active.values()))


def directory_metrics(studio, now):
    """Use the same studio-local daily capacity as the overview."""
    zone = studio_timezone(studio)
    day = now.astimezone(zone).date()
    start = datetime.combine(day, datetime.min.time(), zone)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), zone)
    data = snapshot(studio, start, end, end + timedelta(days=14), now)
    return {row["id"]: row for row in data["rows"]}


def directory_row_metrics(row):
    """Do not imply capacity or assignments for inactive/unavailable resources."""
    if row is None:
        return {"assignment": "Not applicable", "capacity_label": "Not applicable",
                "operational_status": "Not active", "assignment_id": None}
    return {**{key: row[key] for key in ("assignment", "assignment_id", "assignment_current", "assignment_at", "available_hours", "scheduled_hours", "utilization", "assigned_shoots", "overlaps") if key in row}, "capacity_label": (
        f'{row["utilization"]}%' if row["utilization"] is not None else
        "No working capacity" if row["available_hours"] == 0 else "Not configured"),
        "operational_status": row["status"]}

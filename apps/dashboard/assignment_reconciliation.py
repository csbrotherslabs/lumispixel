"""Bounded, opt-in repair of provable current assignment state and missing delivery.

Historical changes cannot be reconstructed from a snapshot. Reconciliation
records a generic current-state update, never invents a past timestamp or sends
to a recipient whose original delivery identity cannot be verified.
"""
from datetime import timedelta
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from .assignment_events import (MODELS, available_record, dispatch_event, member_allowed,
    publish_assignment, state_fingerprint, recover_deleted_event)
from .models import ProfessionalAssignmentEvent, StudioMembership, ScheduleConstraint
from .tenant_integrity import consistent


def latest_events():
    newer = ProfessionalAssignmentEvent.objects.filter(recipient_id=OuterRef("recipient_id"),
        membership_id=OuterRef("membership_id"), record_kind=OuterRef("record_kind"),
        record_id=OuterRef("record_id"), pk__gt=OuterRef("pk"))
    return ProfessionalAssignmentEvent.objects.annotate(newer=Exists(newer)).filter(newer=False)


def _reconcile_record(model, record_id, *, since, studio_id=None, apply=False):
    from .schedule_mutations import lock_studio
    from apps.accounts.models import PhotographerProfile
    owner_field = "studio_id" if model is ScheduleConstraint else "photographer_id"
    row = consistent(model.objects.filter(pk=record_id)).first()
    if row is None or (studio_id is not None and getattr(row, owner_field) != studio_id):
        return 0
    if apply:
        lock_studio(PhotographerProfile.objects.get(pk=getattr(row, owner_field)))
        row = consistent(model.objects.filter(pk=record_id)).select_for_update(of=("self",)).first()
        if row is None:
            return 0
    kind = next(key for key, (target, _) in MODELS.items() if model is target)
    members = row.assigned_members.filter(studio_id=getattr(row, owner_field), status=StudioMembership.Status.ACTIVE).select_related("user", "studio")
    latest = {item.membership_id: item for item in latest_events().filter(
        record_kind=kind, record_id=row.pk, membership__studio_id=getattr(row, owner_field))}
    assigned_ids = set()
    count = 0
    for member in members:
        assigned_ids.add(member.pk)
        if not member_allowed(member, row):
            continue
        event = latest.get(member.pk)
        if event and event.recipient_id != member.user_id:
            event = None
        if not event or event.change in ("removed", "deleted"):
            change = "assigned" if available_record(row) else None
        elif event.state_fingerprint and event.state_fingerprint != state_fingerprint(row):
            change = "cancelled" if not available_record(row) else "completed" if getattr(row, "status", "") in ("completed", "delivered") else "updated"
        else:
            change = None
        if change:
            count += 1
            if apply:
                publish_assignment(row, member, change)
    # Only repair removals with existing recent evidence of assignment.
    for member_id, event in latest.items():
        if member_id in assigned_ids or event.created_at < since or event.change in ("removed", "deleted"):
            continue
        member = event.membership
        if member.user_id == event.recipient_id and member_allowed(member, row):
            count += 1
            if apply:
                publish_assignment(row, member, "removed")
    return count


def reconcile_batch(*, since, studio_id=None, limit=100, cursors=None, apply=False, include_existing=False):
    """Each cursor advances through one bounded cohort; zero means wrap next run."""
    if timezone.is_naive(since) or since > timezone.now():
        raise ValueError("Provide an aware cutover timestamp in the past.")
    if not 1 <= limit <= 1000:
        raise ValueError("Limit must be between 1 and 1000.")
    if include_existing and studio_id is None:
        raise ValueError("Existing records require an explicit studio.")
    cursors = cursors or {}
    next_cursors = {}
    result = {"state_changes": 0, "in_app": 0, "email": 0, "scanned": 0}
    visited = set()
    for kind, (model, _) in MODELS.items():
        owner_field = "studio_id" if model is ScheduleConstraint else "photographer_id"
        rows = model.objects.filter(pk__gt=int(cursors.get(kind, 0)))
        if not include_existing:
            rows = rows.filter(updated_at__gte=since)
        if studio_id is not None:
            rows = rows.filter(**{owner_field: studio_id})
        if model is ScheduleConstraint:
            rows = rows.filter(kind=ScheduleConstraint.Kind.EDITING)
        ids = list(rows.order_by("pk").values_list("pk", flat=True)[:limit])
        next_cursors[kind] = ids[-1] if len(ids) == limit else 0
        for pk in ids:
            visited.add((kind, pk))
            with transaction.atomic():
                result["state_changes"] += _reconcile_record(model, pk, since=since, studio_id=studio_id, apply=apply)
            result["scanned"] += 1
    # Include known current evidence even when the record update bypassed
    # updated_at (e.g. a direct queryset update or through-table operation).
    events = latest_events().filter(pk__gt=int(cursors.get("events", 0)),
        created_at__gte=max(since, timezone.now()-timedelta(days=7)))
    if studio_id is not None:
        events = events.filter(membership__studio_id=studio_id)
    ids = list(events.order_by("pk").values_list("pk", flat=True)[:limit])
    next_cursors["events"] = ids[-1] if len(ids) == limit else 0
    for pk in ids:
        with transaction.atomic():
            event = ProfessionalAssignmentEvent.objects.filter(pk=pk).select_related(
                "recipient", "membership__user", "membership__studio").first()
            if event is None or event.record_kind not in MODELS:
                continue
            if apply:
                from .schedule_mutations import lock_studio
                lock_studio(event.membership.studio)
            result["state_changes"] += recover_deleted_event(event, apply=apply)
            if (event.record_kind, event.record_id) not in visited:
                visited.add((event.record_kind, event.record_id))
                result["state_changes"] += _reconcile_record(MODELS[event.record_kind][0], event.record_id,
                    since=since, studio_id=event.membership.studio_id, apply=apply)
            # In dry-run, count eligible missing channels without writing.
            recovered = dispatch_event(event, apply=apply)
            result["in_app"] += recovered["in_app"]
            result["email"] += recovered["email"]
            result["scanned"] += 1
    return result | {"cursors": next_cursors}

"""Bounded, opt-in repair of provable current assignment state and missing delivery.

Historical changes cannot be reconstructed from a snapshot. Reconciliation
records a generic current-state update, never invents a past timestamp or sends
to a recipient whose original delivery identity cannot be verified.
"""
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from .assignment_events import (MODELS, available_record, dispatch_event, member_allowed,
    publish_assignment, state_fingerprint, recover_deleted_event)
from .models import (ProfessionalAssignmentEvent, StudioMembership, ScheduleConstraint,
    AssignmentDirtyLink, AssignmentRecoveryCheckpoint)
from .tenant_integrity import consistent


def latest_events():
    newer = ProfessionalAssignmentEvent.objects.filter(recipient_id=OuterRef("recipient_id"),
        membership_id=OuterRef("membership_id"), record_kind=OuterRef("record_kind"),
        record_id=OuterRef("record_id"), pk__gt=OuterRef("pk"))
    return ProfessionalAssignmentEvent.objects.annotate(newer=Exists(newer)).filter(newer=False)


def _reconcile_record(model, record_id, *, since, studio_id=None, apply=False, membership_id=None):
    from .schedule_mutations import lock_studio
    from apps.accounts.models import PhotographerProfile
    owner_field = "studio_id" if model is ScheduleConstraint else "photographer_id"
    row = consistent(model.objects.filter(pk=record_id)).first()
    if row is None or (studio_id is not None and getattr(row, owner_field) != studio_id):
        return 0
    if apply:
        lock_studio(PhotographerProfile.objects.get(pk=getattr(row, owner_field)))
        row = consistent(model.objects.filter(pk=record_id)).select_for_update(of=("self",)).first()
        if row is None or (studio_id is not None and getattr(row, owner_field) != studio_id):
            return 0
    kind = next(key for key, (target, _) in MODELS.items() if model is target)
    members = row.assigned_members.filter(studio_id=getattr(row, owner_field), status=StudioMembership.Status.ACTIVE).select_related("user", "studio")
    latest = {item.membership_id: item for item in latest_events().filter(
        record_kind=kind, record_id=row.pk, membership__studio_id=getattr(row, owner_field))}
    if membership_id is not None:
        members = members.filter(pk=membership_id)
        latest = {pk: event for pk, event in latest.items() if pk == membership_id}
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
        if member_id in assigned_ids or (membership_id is None and event.created_at < since) or event.change in ("removed", "deleted"):
            continue
        member = event.membership
        if member.user_id == event.recipient_id and member_allowed(member, row):
            count += 1
            if apply:
                publish_assignment(row, member, "removed")
    return count


def reconcile_batch(*, since, studio_id=None, limit=100, cursors=None, apply=False, include_existing=False, fence=None):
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
                if fence:
                    fence()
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
            if fence:
                fence()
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
    # Transactional through-table evidence catches old records whose timestamps
    # did not change. Process only the affected membership, not unrelated
    # historical assignments. Revision-conditional deletion avoids lost writes.
    dirty = AssignmentDirtyLink.objects.filter(updated_at__gte=since)
    if studio_id is not None:
        dirty = dirty.filter(studio_id=studio_id)
    for link in list(dirty.order_by("updated_at", "pk")[:limit]):
        if link.record_kind not in MODELS:
            continue
        if not apply and (link.record_kind, link.record_id) in visited:
            continue
        with transaction.atomic():
            if fence:
                fence()
            model = MODELS[link.record_kind][0]
            result["state_changes"] += _reconcile_record(model, link.record_id, since=since,
                studio_id=link.studio_id, membership_id=link.membership_id, apply=apply)
            if not model._base_manager.filter(pk=link.record_id).exists():
                previous = latest_events().filter(record_kind=link.record_kind, record_id=link.record_id,
                    membership_id=link.membership_id, membership__studio_id=link.studio_id).select_related(
                        "recipient", "membership__user", "membership__studio").first()
                if previous:
                    result["state_changes"] += recover_deleted_event(previous, apply=apply)
            if apply:
                AssignmentDirtyLink.objects.filter(pk=link.pk, revision=link.revision).delete()
            result["scanned"] += 1
    return result | {"cursors": next_cursors}


CHECKPOINT_KEY = "professional-assignment"


class ReconciliationLeaseLost(RuntimeError):
    """The worker must stop before performing another state change."""


def lease_duration():
    # The global hard task limit is configurable. Never allow a lease to expire
    # solely because a worker is still inside its legitimate execution budget.
    return timedelta(seconds=max(900, settings.CELERY_TASK_TIME_LIMIT + 120))


def fence_lease(token):
    """Hold the checkpoint row lock through the caller's entire write unit.

    This is a database fencing check, not a cache hint: a worker that has lost
    ownership cannot mutate events, delete evidence, or overwrite checkpoints.
    A takeover must wait until the preceding atomic unit has committed.
    """
    checkpoint = AssignmentRecoveryCheckpoint.objects.select_for_update().get(key=CHECKPOINT_KEY)
    now = timezone.now()
    if checkpoint.lease_token != token or not checkpoint.lease_until or checkpoint.lease_until <= now:
        raise ReconciliationLeaseLost("Assignment reconciliation ownership lost.")
    if checkpoint.lease_until - now < lease_duration() / 2:
        checkpoint.lease_until = now + lease_duration()
        checkpoint.save(update_fields=["lease_until", "updated_at"])
    return checkpoint


def run_coordinated_reconciliation(*, since, limit=100, studio_id=None, cursors=None,
                                   include_existing=False, scheduled=False):
    """Share one fenced ownership protocol between manual and scheduled repair."""
    from uuid import uuid4
    if timezone.is_naive(since) or since > timezone.now():
        raise ValueError("Provide an aware cutover timestamp in the past.")
    if not 1 <= limit <= 1000:
        raise ValueError("Limit must be between 1 and 1000.")
    if not scheduled and studio_id is None:
        raise ValueError("Manual repair requires an explicit studio.")
    token = uuid4().hex
    with transaction.atomic():
        checkpoint, _ = AssignmentRecoveryCheckpoint.objects.get_or_create(key=CHECKPOINT_KEY, defaults={"cutover": since})
        checkpoint = AssignmentRecoveryCheckpoint.objects.select_for_update().get(pk=checkpoint.pk)
        now = timezone.now()
        if checkpoint.lease_until and checkpoint.lease_until > now:
            return {"enabled": True, "busy": True}
        if scheduled and checkpoint.cutover != since:
            checkpoint.cutover = since
            checkpoint.cursors = {}
            checkpoint.last_success_at = None
            checkpoint.last_failure_at = None
            checkpoint.last_error_type = ""
            checkpoint.last_result = {}
        checkpoint.lease_token = token
        checkpoint.lease_until = now + lease_duration()
        checkpoint.save(update_fields=["cutover", "cursors", "lease_token", "lease_until",
            "last_success_at", "last_failure_at", "last_error_type", "last_result", "updated_at"])
        if scheduled:
            cursors = checkpoint.cursors
    try:
        result = reconcile_batch(since=since, studio_id=studio_id, limit=limit, cursors=cursors,
            include_existing=include_existing, apply=True, fence=lambda: fence_lease(token))
        with transaction.atomic():
            checkpoint = fence_lease(token)
            if scheduled:
                checkpoint.cursors = result["cursors"]
                # Only discard pre-cutover evidence, in bounded batches. Never
                # silently expire pending post-cutover evidence.
                obsolete = AssignmentDirtyLink.objects.filter(
                    updated_at__lt=min(since, timezone.now()-timedelta(days=7)))
                ids = list(obsolete.order_by("updated_at", "pk").values_list("pk", flat=True)[:limit])
                obsolete.filter(pk__in=ids).delete()
                checkpoint.last_success_at = timezone.now()
                checkpoint.last_result = {key: result[key] for key in ("state_changes", "in_app", "email", "scanned")}
                checkpoint.last_error_type = ""
                checkpoint.save(update_fields=["cursors", "last_success_at", "last_result", "last_error_type", "updated_at"])
        return result
    except Exception as exc:
        if scheduled:
            AssignmentRecoveryCheckpoint.objects.filter(key=CHECKPOINT_KEY, lease_token=token).update(
                last_failure_at=timezone.now(), last_error_type=type(exc).__name__[:120], updated_at=timezone.now())
        raise
    finally:
        AssignmentRecoveryCheckpoint.objects.filter(key=CHECKPOINT_KEY, lease_token=token).update(
            lease_token="", lease_until=None, updated_at=timezone.now())


def run_scheduled_reconciliation(*, since, limit=100):
    return run_coordinated_reconciliation(since=since, limit=limit, scheduled=True)


def recovery_health(*, since=None):
    """Read-only aggregate operational metrics; no recipient or record content."""
    checkpoint = AssignmentRecoveryCheckpoint.objects.filter(key=CHECKPOINT_KEY).first()
    pending = AssignmentDirtyLink.objects.all()
    if since is not None:
        pending = pending.filter(updated_at__gte=since)
    oldest = pending.order_by("updated_at").values_list("updated_at", flat=True).first()
    now = timezone.now()
    return {
        "enabled": getattr(settings, "ASSIGNMENT_RECONCILIATION_ENABLED", False),
        "cutover": since,
        "pending_links": pending.count(),
        "oldest_pending_at": oldest,
        "oldest_pending_seconds": max(0, int((now-oldest).total_seconds())) if oldest else 0,
        "lease_active": bool(checkpoint and checkpoint.lease_until and checkpoint.lease_until > now),
        "lease_expired": bool(checkpoint and checkpoint.lease_token and checkpoint.lease_until and checkpoint.lease_until <= now),
        "last_success_at": checkpoint.last_success_at if checkpoint else None,
        "last_failure_at": checkpoint.last_failure_at if checkpoint else None,
        "last_error_type": checkpoint.last_error_type if checkpoint else "",
        "last_result": checkpoint.last_result if checkpoint else {},
    }

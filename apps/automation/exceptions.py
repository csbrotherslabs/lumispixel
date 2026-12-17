"""Bounded reconciliation and governed exception actions.

Only evidence clears a finding. Reconciliation never sends email or replays
handlers; explicit operator retry delegates to governed domain services.
"""
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import OperationalException as ExceptionRecord, ExceptionScanCursor
from .obligations import assess, sources, CLEAR_EVIDENCE


def _actor(user):
    from apps.internal_ops.intelligence_contracts import fresh_actor
    actor = fresh_actor(user)
    if not actor.is_superuser:
        raise PermissionDenied
    return actor


def _audit(row, actor, action, reason=""):
    from apps.internal_ops.models import InternalAuditEvent
    InternalAuditEvent.objects.create(actor=getattr(actor, "employee_profile", None),
        category=InternalAuditEvent.Category.SYSTEM, action="automation.exception." + action,
        target_type="automation_exception", target_id=str(row.pk), summary="Automation exception " + action,
        reason=reason, metadata={"user_id": str(actor.pk), "source": row.source,
                                "source_id": row.source_id, "code": row.code,
                                "assigned_to_id": str(row.assigned_to_id) if row.assigned_to_id else None})


def _native_key(qs, value):
    return qs.model._meta.pk.to_python(value)


def _source_row(source, source_id, definitions):
    entry = definitions.get(source)
    if not entry:
        return None
    qs, _ = entry
    # Source lock precedes exception lock. Never lock unrelated joined rows.
    return qs.select_for_update(of=("self",)).filter(pk=_native_key(qs, source_id)).first()


@transaction.atomic
def refresh(source, source_id, definitions=None):
    definitions = sources() if definitions is None else definitions
    if source in definitions:
        source_id = str(_native_key(definitions[source][0], source_id))
    else:
        source_id = str(source_id)
    data = _source_row(source, source_id, definitions)
    code, evidence = assess(source, data)
    row = ExceptionRecord.objects.select_for_update().filter(source=source, source_id=source_id).first()
    now = timezone.now()
    if row is None:
        if not code:
            return None
        return ExceptionRecord.objects.create(source=source, source_id=source_id, code=code,
                                               evidence=evidence, first_seen_at=now, last_checked_at=now)
    if code:
        if row.status == ExceptionRecord.Status.RESOLVED or row.code != code:
            row.status = ExceptionRecord.Status.OPEN
            row.acknowledged_at = None
            row.resolved_at = None
            row.first_seen_at = now
        row.code = code
    elif evidence in CLEAR_EVIDENCE and row.status != ExceptionRecord.Status.RESOLVED:
        row.status = ExceptionRecord.Status.RESOLVED
        row.resolved_at = now
    if row.status != ExceptionRecord.Status.RESOLVED or evidence in CLEAR_EVIDENCE:
        row.evidence = evidence
    row.last_checked_at = now
    row.save(update_fields=["status", "code", "evidence", "acknowledged_at", "resolved_at",
                            "first_seen_at", "last_checked_at"])
    return row


def reconcile(limit=25):
    if not 1 <= limit <= 100:
        raise ValueError("Invalid reconciliation batch size")
    definitions = sources()
    # Revisit unresolved rows independently of discovery, including vanished or
    # disabled sources. Rotation by last_checked prevents a stuck first page.
    pending = list(ExceptionRecord.objects.exclude(status="resolved").order_by(
        "last_checked_at", "pk").values_list("source", "source_id")[:limit])
    for source, pk in pending:
        refresh(source, pk, definitions)
    discovered = 0
    for source, (qs, predicate) in definitions.items():
        # Serialize cursor advancement; rollback the cursor if a scan fails.
        with transaction.atomic():
            cursor, _ = ExceptionScanCursor.objects.select_for_update().get_or_create(source=source)
            candidates = qs.filter(predicate)
            if cursor.last_pk:
                candidates = candidates.filter(pk__gt=_native_key(qs, cursor.last_pk))
            ids = list(candidates.order_by("pk").values_list("pk", flat=True)[:limit])
            for pk in ids:
                refresh(source, pk, definitions)
            cursor.last_pk = str(ids[-1]) if len(ids) == limit else ""
            cursor.last_completed_at = timezone.now() if len(ids) < limit else cursor.last_completed_at
            cursor.save(update_fields=["last_pk", "last_completed_at"])
            discovered += len(ids)
    return {"rechecked": len(pending), "candidates": discovered}


def visible(user):
    _actor(user)
    return ExceptionRecord.objects.all()


@transaction.atomic
def transition(*, exception_id, user, action, reason, assignee_id=None):
    actor = _actor(user)
    reason = (reason or "").strip()
    if not reason or len(reason) > 500:
        raise ValidationError("A reason of at most 500 characters is required.")
    identity = ExceptionRecord.objects.filter(pk=exception_id).values_list("source", "source_id").first()
    if identity is None:
        raise ExceptionRecord.DoesNotExist
    # Same lock ordering as reconciliation. A stale request cannot acknowledge
    # or assign an already cleared exception.
    definitions = sources()
    _source_row(*identity, definitions)
    previous = ExceptionRecord.objects.select_for_update().get(pk=exception_id).status
    row = refresh(*identity, definitions=definitions)
    if action == "resolve":
        if previous == ExceptionRecord.Status.RESOLVED or row.status != ExceptionRecord.Status.RESOLVED or row.evidence not in CLEAR_EVIDENCE:
            raise ValidationError("Resolution requires authoritative clearance evidence.")
    elif row.status == ExceptionRecord.Status.RESOLVED:
        raise ValidationError("Exception is already resolved.")
    elif action == "acknowledge":
        if row.status != ExceptionRecord.Status.OPEN:
            raise ValidationError("Exception is already acknowledged.")
        row.status = ExceptionRecord.Status.ACKNOWLEDGED
        row.acknowledged_at = timezone.now()
        row.save(update_fields=["status", "acknowledged_at"])
    elif action == "retry":
        if row.code != "execution_failed" or row.evidence != "observed":
            raise ValidationError("Only eligible failed database executions can be retried.")
        if row.source == "platform":
            from .recovery import retry_failed
            retry_failed(job_id=row.source_id, user=actor, reason=reason)
        elif row.source == "workflow":
            from apps.workflows.recovery import retry_failed
            retry_failed(row.source_id, actor, reason)
        elif row.source == "support":
            from apps.internal_ops.support_notification_events import retry_failed
            retry_failed(row.source_id, actor, reason)
        else:
            raise ValidationError("This source cannot be replayed.")
        row.evidence = "pending"
        row.save(update_fields=["evidence"])
    elif action == "assign":
        try:
            # The user model has a UUID primary key, not an integer employee ID.
            assignee_id = UUID(str(assignee_id))
        except (ValueError, TypeError, AttributeError):
            raise ValidationError("Select an eligible administrator.") from None
        assignee = get_user_model().objects.filter(pk=assignee_id, is_active=True, is_superuser=True).first()
        if assignee is None:
            raise ValidationError("Select an eligible administrator.")
        _actor(assignee)
        row.assigned_to = assignee
        row.save(update_fields=["assigned_to"])
    else:
        raise ValidationError("Unsupported exception action.")
    _audit(row, actor, action, reason)
    return row

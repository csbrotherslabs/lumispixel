"""Bridge persisted assignments to the existing inbox and durable email outbox."""
from datetime import datetime, timedelta, timezone as utc
import hashlib
import json

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.clients.models import ClientSession, MiniSession
from apps.galleries.models import Gallery
from apps.notifications.events import emit
from apps.notifications.email_delivery import delivery_key, public_url, queue_transactional_email
from .access import access_for, studio_account_eligible
from .models import ProfessionalAssignmentEvent, ProfessionalNotificationPreference, ScheduleConstraint, StudioMembership

MODELS = {"booking": (ClientSession, "bookings"), "gallery": (Gallery, "galleries"),
          "mini": (MiniSession, "schedule"), "editing": (ScheduleConstraint, "schedule")}
KINDS = {model: kind for kind, (model, module) in MODELS.items()}
LABELS = {"assigned": "New assignment", "removed": "Assignment removed",
          "updated": "Assignment updated", "rescheduled": "Assignment rescheduled",
          "cancelled": "Assignment cancelled", "completed": "Assignment completed",
          "deleted": "Assignment removed"}
MESSAGE = "Your professional work has changed. Sign in to review your current assignments."


def studio_id(obj):
    return obj.studio_id if isinstance(obj, ScheduleConstraint) else obj.photographer_id


def valid_record(obj):
    if isinstance(obj, ScheduleConstraint):
        return obj.kind == ScheduleConstraint.Kind.EDITING
    from .tenant_integrity import consistent
    return type(obj) in KINDS and consistent(type(obj).objects.filter(pk=obj.pk)).exists()


def member_allowed(member, obj):
    if (member.studio_id != studio_id(obj) or member.status != StudioMembership.Status.ACTIVE
            or not member.user_id or not member.user.can_login or not member.user.email_verified
            or member.user.required_password_reset or not valid_record(obj)):
        return False
    try:
        return access_for(member.user, studio=member.studio).allows_view(MODELS[KINDS[type(obj)]][1])
    except PermissionDenied:
        return False


def available_record(obj):
    if isinstance(obj, Gallery):
        return not obj.deleted_at and not obj.archived_at and obj.status not in (
            Gallery.Status.ARCHIVED, Gallery.Status.EXPIRED)
    if isinstance(obj, (ClientSession, MiniSession)):
        return obj.status != "cancelled"
    return valid_record(obj)


def preferences(user):
    row = ProfessionalNotificationPreference.objects.filter(user=user).first()
    return (row.in_app, row.email) if row else (True, False)


def state_fingerprint(obj):
    def normalized(value):
        return value.astimezone(utc.utc).isoformat() if isinstance(value, datetime) and timezone.is_aware(value) else str(value)
    state = {field: normalized(getattr(obj, field, "")) for field in (
        "status", "starts_at", "ends_at", "duration_minutes", "location", "kind",
        "archived_at", "deleted_at", "slot_count", "slot_duration_minutes", "buffer_minutes")}
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


@transaction.atomic
def publish_assignment(obj, member, change):
    if change not in LABELS or not member_allowed(member, obj):
        return
    if change == "assigned" and not available_record(obj):
        return
    # Reload the membership before recording evidence; use a unique transition
    # key instead of acquiring membership locks in a different scheduling order.
    member = StudioMembership.objects.select_related("user", "studio").filter(pk=member.pk).first()
    if member is None or not member_allowed(member, obj):
        return
    fingerprint = state_fingerprint(obj)
    history = ProfessionalAssignmentEvent.objects.filter(recipient=member.user, membership=member,
        record_kind=KINDS[type(obj)], record_id=obj.pk)
    latest = history.order_by("-pk").first()
    if latest and latest.change == change and latest.state_fingerprint == fingerprint:
        return
    in_app, email = preferences(member.user)
    transition = hashlib.sha256(f"{member.user_id}:{member.pk}:{KINDS[type(obj)]}:{obj.pk}:{change}:{fingerprint}:{latest.pk if latest else 0}".encode()).hexdigest()
    event, created = ProfessionalAssignmentEvent.objects.get_or_create(transition_key=transition,
        defaults=dict(recipient=member.user, membership=member, record_kind=KINDS[type(obj)],
            record_id=obj.pk, change=change, state_fingerprint=fingerprint, email_expected=email, in_app_expected=in_app))
    if not created:
        return
    key = f"professional.assignment:{event.pk}"
    if email:
        event.recipient_email_key = delivery_key(event_key=key, recipients=[member.user.email])
        event.save(update_fields=["recipient_email_key"])
    if change != "deleted":
        dispatch_event(event)
    return event


@transaction.atomic
def dispatch_event(event, *, apply=True):
    """Create missing channel obligations, preserving original preference/recipient evidence."""
    from apps.notifications.models import EmailDelivery, EmailIntent, NotificationEventReceipt
    qs = ProfessionalAssignmentEvent.objects.select_related("recipient", "membership__user", "membership__studio")
    if apply:
        qs = qs.select_for_update(of=("self",))
    event = qs.filter(pk=event.pk).first()
    if not event_eligible(event) or event.created_at + timedelta(days=7) <= timezone.now():
        return {"in_app": 0, "email": 0}
    key = f"professional.assignment:{event.pk}"
    user = event.recipient
    in_app, email = preferences(user)
    url = reverse("accounts:professional-assignments")
    result = {"in_app": 0, "email": 0}
    if in_app and event.in_app_expected and not NotificationEventReceipt.objects.filter(
            recipient=user, event_key=hashlib.sha256(key.encode()).hexdigest()).exists():
        if apply:
            emit(recipient=user, event_key=key, title=LABELS[event.change],
                 message=MESSAGE, action_url=url)
        result["in_app"] = 1
    expiry = event.created_at + timedelta(days=7)
    if (email and event.email_expected and expiry > timezone.now()
            and event.recipient_email_key
            and event.recipient_email_key == delivery_key(event_key=key, recipients=[user.email])
            and not EmailDelivery.objects.filter(event_key=key).exists()
            and not EmailIntent.objects.filter(event_key=key).filter(
                Q(cancelled_at__isnull=False) | Q(delivery__isnull=False)).exists()):
        if apply:
            queue_transactional_email(event_key=key, subject="LumisPixel professional update",
                plain_body=MESSAGE + "\n\n" + public_url(url), recipients=[user.email],
                lifecycle_kind="professional.assignment", lifecycle_context={"event_id": event.pk},
                expires_at=expiry,
                supersession_scope=f"professional.assignment:{user.pk}:{event.membership_id}:{event.record_kind}:{event.record_id}")
        result["email"] = 1
    return result


def event_eligible(event):
    if not event or event.record_kind not in MODELS or event.change not in LABELS:
        return False
    member, user = event.membership, event.recipient
    if member.user_id != user.pk or not studio_account_eligible(user) or member.status != StudioMembership.Status.ACTIVE:
        return False
    if ProfessionalAssignmentEvent.objects.filter(recipient=user, membership=member,
            record_kind=event.record_kind, record_id=event.record_id, pk__gt=event.pk).exists():
        return False
    model = MODELS[event.record_kind][0]
    owner_field = "studio_id" if model is ScheduleConstraint else "photographer_id"
    obj = model.objects.filter(pk=event.record_id, **{owner_field: member.studio_id}).first()
    if event.change == "deleted":
        # A deletion signal publishes while the row is still present. The
        # original dispatch is handled after deletion by the recovery worker.
        if model.objects.filter(pk=event.record_id).exists():
            return False
        try:
            return access_for(user, studio=member.studio).allows_view(MODELS[event.record_kind][1])
        except PermissionDenied:
            return False
    if not obj or not member_allowed(member, obj):
        return False
    if event.state_fingerprint and event.state_fingerprint != state_fingerprint(obj):
        return False
    assigned = obj.assigned_members.filter(pk=member.pk).exists()
    if event.change == "removed":
        return not assigned
    return assigned and (event.change == "cancelled" or available_record(obj))


def delivery_eligible(delivery):
    event = ProfessionalAssignmentEvent.objects.select_related(
        "recipient", "membership__user", "membership__studio").filter(
        pk=delivery.lifecycle_context.get("event_id")).first()
    return bool(event and event_eligible(event) and preferences(event.recipient)[1]
        and [value.casefold() for value in delivery.recipients] == [event.recipient.email.casefold()])


@transaction.atomic
def recover_deleted_event(previous, *, apply=False):
    """Infer only a current removal, from recent assignment evidence and actual absence."""
    if previous.change in ("removed", "deleted") or previous.record_kind not in MODELS:
        return 0
    member = previous.membership
    user = previous.recipient
    if member.user_id != user.pk or member.status != StudioMembership.Status.ACTIVE or not studio_account_eligible(user):
        return 0
    model, module = MODELS[previous.record_kind]
    if model._base_manager.filter(pk=previous.record_id).exists():
        return 0
    try:
        if not access_for(user, studio=member.studio).allows_view(module):
            return 0
    except PermissionDenied:
        return 0
    if ProfessionalAssignmentEvent.objects.filter(recipient=user, membership=member,
            record_kind=previous.record_kind, record_id=previous.record_id, pk__gt=previous.pk).exists():
        return 0
    if not apply:
        return 1
    in_app, email = preferences(user)
    transition = hashlib.sha256(f"recovery:deleted:{previous.pk}".encode()).hexdigest()
    event, created = ProfessionalAssignmentEvent.objects.get_or_create(transition_key=transition, defaults=dict(
        recipient=user, membership=member, record_kind=previous.record_kind, record_id=previous.record_id,
        change="deleted", state_fingerprint=previous.state_fingerprint, in_app_expected=in_app, email_expected=email))
    if not created:
        return 0
    if email:
        event.recipient_email_key = delivery_key(event_key=f"professional.assignment:{event.pk}", recipients=[user.email])
        event.save(update_fields=["recipient_email_key"])
    dispatch_event(event)
    return 1

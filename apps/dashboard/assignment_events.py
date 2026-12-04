"""Bridge persisted assignments to the existing inbox and durable email outbox."""
from datetime import datetime, timedelta, timezone as utc
import hashlib
import json

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.clients.models import ClientSession, MiniSession
from apps.galleries.models import Gallery
from apps.notifications.events import emit
from apps.notifications.email_delivery import public_url, queue_transactional_email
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
    if isinstance(obj, ClientSession):
        return obj.client.photographer_id == obj.photographer_id
    if isinstance(obj, Gallery):
        return ((not obj.client_id or obj.client.photographer_id == obj.photographer_id)
                and (not obj.booking_id or (obj.booking.photographer_id == obj.photographer_id
                     and (not obj.client_id or obj.booking.client_id == obj.client_id))))
    if isinstance(obj, ScheduleConstraint):
        return obj.kind == ScheduleConstraint.Kind.EDITING
    return isinstance(obj, MiniSession)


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
    def normalized(value):
        return value.astimezone(utc.utc).isoformat() if isinstance(value, datetime) and timezone.is_aware(value) else str(value)
    state = {field: normalized(getattr(obj, field, "")) for field in (
        "status", "starts_at", "ends_at", "duration_minutes", "location", "kind",
        "archived_at", "deleted_at", "slot_count", "slot_duration_minutes", "buffer_minutes")}
    fingerprint = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    history = ProfessionalAssignmentEvent.objects.filter(recipient=member.user, membership=member,
        record_kind=KINDS[type(obj)], record_id=obj.pk)
    latest = history.order_by("-pk").first()
    if latest and latest.change == change and latest.state_fingerprint == fingerprint:
        return
    in_app, email = preferences(member.user)
    transition = hashlib.sha256(f"{member.user_id}:{member.pk}:{KINDS[type(obj)]}:{obj.pk}:{change}:{fingerprint}:{latest.pk if latest else 0}".encode()).hexdigest()
    event, created = ProfessionalAssignmentEvent.objects.get_or_create(transition_key=transition,
        defaults=dict(recipient=member.user, membership=member, record_kind=KINDS[type(obj)],
            record_id=obj.pk, change=change, state_fingerprint=fingerprint, email_expected=email))
    if not created:
        return
    key = f"professional.assignment:{event.pk}"
    url = reverse("accounts:professional-assignments")
    if in_app:
        emit(recipient=member.user, event_key=key, title=LABELS[change],
             message=MESSAGE, action_url=url)
    if email:
        queue_transactional_email(event_key=key, subject="LumisPixel professional update",
            plain_body=MESSAGE + "\n\n" + public_url(url), recipients=[member.user.email],
            lifecycle_kind="professional.assignment", lifecycle_context={"event_id": event.pk},
            expires_at=timezone.now() + timedelta(days=7),
            supersession_scope=f"professional.assignment:{member.user_id}:{member.pk}:{event.record_kind}:{event.record_id}")


def delivery_eligible(delivery):
    event = ProfessionalAssignmentEvent.objects.select_related(
        "recipient", "membership__user", "membership__studio").filter(
        pk=delivery.lifecycle_context.get("event_id")).first()
    if not event or event.record_kind not in MODELS or event.change not in LABELS:
        return False
    member, user = event.membership, event.recipient
    if member.user_id != user.pk or not studio_account_eligible(user) or member.status != StudioMembership.Status.ACTIVE or not preferences(user)[1]:
        return False
    if [value.casefold() for value in delivery.recipients] != [user.email.casefold()]:
        return False
    if ProfessionalAssignmentEvent.objects.filter(recipient=user, membership=member,
            record_kind=event.record_kind, record_id=event.record_id, pk__gt=event.pk).exists():
        return False
    model = MODELS[event.record_kind][0]
    owner_field = "studio_id" if model is ScheduleConstraint else "photographer_id"
    obj = model.objects.filter(pk=event.record_id, **{owner_field: member.studio_id}).first()
    if event.change == "deleted":
        if obj is not None:
            return False
        try:
            return access_for(user, studio=member.studio).allows_view(MODELS[event.record_kind][1])
        except PermissionDenied:
            return False
    if not obj or not member_allowed(member, obj):
        return False
    assigned = obj.assigned_members.filter(pk=member.pk).exists()
    if event.change == "removed":
        return not assigned
    return assigned and (event.change == "cancelled" or available_record(obj))

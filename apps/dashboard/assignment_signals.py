"""Capture changes to canonical M2M assignments and persisted lifecycle fields."""
from django.db.models.signals import m2m_changed, post_save, pre_save, pre_delete, post_delete
from django.core.exceptions import ValidationError
from apps.clients.models import Client

from .assignment_events import KINDS, dispatch_event, publish_assignment
from .models import StudioMembership

FIELDS = ("status", "starts_at", "ends_at", "duration_minutes", "location",
          "slot_duration_minutes", "slot_count", "buffer_minutes", "archived_at", "deleted_at", "kind")


def assignment_changed(sender, instance, action, reverse, model, pk_set, using, **kwargs):
    if using != "default":
        return
    attr = "_professional_removed_" + sender._meta.model_name
    if reverse:
        # Reverse manager: instance is a membership, model is the assigned record.
        related = getattr(instance, sender._meta.model_name, None)
        target = model
        field = "assigned_members"
        if action in ("pre_remove", "pre_clear"):
            qs = target.objects.filter(**{field: instance})
            if action == "pre_remove":
                qs = qs.filter(pk__in=pk_set)
            setattr(instance, attr, list(qs.values_list("pk", flat=True)))
        if action in ("post_remove", "post_clear", "post_add"):
            ids = pk_set if action == "post_add" else getattr(instance, attr, [])
            for obj in target.objects.filter(pk__in=ids or []):
                publish_assignment(obj, instance, "assigned" if action == "post_add" else "removed")
        return
    if action in ("pre_remove", "pre_clear"):
        qs = instance.assigned_members.all()
        if action == "pre_remove":
            qs = qs.filter(pk__in=pk_set)
        setattr(instance, attr, list(qs.values_list("pk", flat=True)))
    if action in ("post_remove", "post_clear", "post_add"):
        ids = pk_set if action == "post_add" else getattr(instance, attr, [])
        for member in StudioMembership.objects.filter(pk__in=ids or []).select_related("user", "studio"):
            publish_assignment(instance, member, "assigned" if action == "post_add" else "removed")


def before_save(sender, instance, raw=False, using="default", update_fields=None, **kwargs):
    instance._professional_before = None
    if raw or using != "default" or not instance.pk:
        return
    fields = {f.name for f in sender._meta.concrete_fields} & set(FIELDS)
    if update_fields is not None:
        fields &= set(update_fields)
    if fields:
        instance._professional_before = sender.objects.filter(pk=instance.pk).values(*fields).first()


def after_save(sender, instance, created, raw=False, using="default", **kwargs):
    previous = getattr(instance, "_professional_before", None)
    if created or raw or using != "default" or previous is None:
        return
    changed = {field for field, value in previous.items() if value != getattr(instance, field)}
    if not changed:
        return
    status = getattr(instance, "status", "")
    if ("status" in changed and status in ("cancelled", "archived", "expired")) or (
            "deleted_at" in changed and getattr(instance, "deleted_at", None)) or (
            "archived_at" in changed and getattr(instance, "archived_at", None)):
        change = "cancelled"
    elif "status" in changed and status in ("completed", "delivered"):
        change = "completed"
    elif changed & {"starts_at", "ends_at", "duration_minutes", "location", "slot_duration_minutes", "slot_count", "buffer_minutes"}:
        change = "rescheduled"
    else:
        change = "updated"
    for member in instance.assigned_members.select_related("user", "studio"):
        publish_assignment(instance, member, change)


def before_delete(sender, instance, using="default", origin=None, **kwargs):
    # Ignore account/studio cascade teardown; only direct domain deletions.
    if using != "default" or (origin is not None and getattr(origin, "model", type(origin)) is not sender):
        return
    instance._professional_deleted_events = []
    for member in instance.assigned_members.select_related("user", "studio"):
        event = publish_assignment(instance, member, "deleted")
        if event:
            instance._professional_deleted_events.append(event)


def after_delete(sender, instance, using="default", **kwargs):
    if using == "default":
        for event in getattr(instance, "_professional_deleted_events", []):
            dispatch_event(event)


for model in KINDS:
    label = model._meta.label
    m2m_changed.connect(assignment_changed, sender=model.assigned_members.through,
                        dispatch_uid=f"professional.assignments.{label}")
    pre_save.connect(before_save, sender=model, dispatch_uid=f"professional.before.{label}")
    post_save.connect(after_save, sender=model, dispatch_uid=f"professional.after.{label}")
    pre_delete.connect(before_delete, sender=model, dispatch_uid=f"professional.delete.{label}")
    post_delete.connect(after_delete, sender=model, dispatch_uid=f"professional.deleted.{label}")


def validate_assignment_members(sender, instance, action, reverse, model, pk_set, using, **kwargs):
    """Reject cross-studio writes via either related manager, including Client."""
    if action != "pre_add" or not pk_set:
        return
    from .models import ScheduleConstraint
    record_model = model if reverse else type(instance)
    owner_field = "studio_id" if record_model is ScheduleConstraint else "photographer_id"
    if reverse:
        studio_id = StudioMembership._base_manager.using(using).filter(pk=instance.pk).values_list("studio_id", flat=True).first()
        valid = record_model._base_manager.using(using).filter(pk__in=pk_set, **{owner_field: studio_id})
    else:
        studio_id = record_model._base_manager.using(using).filter(pk=instance.pk).values_list(owner_field, flat=True).first()
        valid = StudioMembership._base_manager.using(using).filter(pk__in=pk_set, studio_id=studio_id)
    if studio_id is None or valid.count() != len(pk_set):
        raise ValidationError("The member and assigned record must belong to the same studio.")


for record_model in (*KINDS, Client):
    m2m_changed.connect(validate_assignment_members, sender=record_model.assigned_members.through,
        dispatch_uid=f"tenant.assignment.{record_model._meta.label}")

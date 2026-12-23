"""Queue derivative generation when photo upload becomes complete."""
from django.db import transaction
from django.db.models.signals import post_save, m2m_changed
from django.core.exceptions import ValidationError
from django.dispatch import receiver

from .models import GalleryPhoto


@receiver(post_save, sender=GalleryPhoto)
def queue_gallery_derivatives(sender, instance, **kwargs):
    if kwargs.get("raw"):
        return
    if instance.status != GalleryPhoto.Status.COMPLETED or not instance.file:
        return
    update_fields = kwargs.get("update_fields")
    if not kwargs.get("created") and update_fields is not None and "status" not in update_fields and "file" not in update_fields:
        return
    from .tasks import generate_gallery_photo_derivatives
    photo_id = instance.pk
    # A broker outage must not turn an already committed upload into a failed
    # HTTP response. Missing derivatives can be recovered by the backfill command.
    transaction.on_commit(
        lambda: generate_gallery_photo_derivatives.delay(photo_id), robust=True
    )

from .models import Gallery


@receiver(post_save, sender=Gallery)
def queue_gallery_cover_derivatives(sender, instance, **kwargs):
    if kwargs.get("raw") or (kwargs.get("created") and not instance.cover_image):
        return
    fields = kwargs.get("update_fields")
    if fields is not None and "cover_image" not in fields:
        return
    from .card_derivatives import queue_card_refresh
    queue_card_refresh(instance.pk)


from .models import GalleryOrderItem


@receiver(m2m_changed, sender=GalleryOrderItem.selected_photos.through,
          dispatch_uid="tenant.gallery_order_selected_photos")
def validate_order_photo_links(sender, instance, action, reverse, pk_set, using, **kwargs):
    if action != "pre_add" or not pk_set:
        return
    if reverse:
        identity = GalleryPhoto._base_manager.using(using).filter(pk=instance.pk).values_list("gallery_id", "photographer_id").first()
        valid = GalleryOrderItem._base_manager.using(using).filter(pk__in=pk_set,
            order__gallery_id=identity[0], order__photographer_id=identity[1]) if identity else GalleryOrderItem.objects.none()
    else:
        identity = GalleryOrderItem._base_manager.using(using).filter(pk=instance.pk).values_list("order__gallery_id", "order__photographer_id").first()
        valid = GalleryPhoto._base_manager.using(using).filter(pk__in=pk_set,
            gallery_id=identity[0], photographer_id=identity[1]) if identity else GalleryPhoto.objects.none()
    if not identity or valid.count() != len(pk_set):
        raise ValidationError("Selected photos must belong to the order's own gallery and studio.")

# Register the always-on shared gallery ORM interlock.
from . import deletion_guard  # noqa: F401, E402

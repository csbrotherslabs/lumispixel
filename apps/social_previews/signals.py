from django.conf import settings
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.galleries.derivative_dispatch import enqueue_after_commit
from apps.galleries.models import Gallery, GalleryPermission, GalleryPhoto

from .tasks import generate


@receiver(post_save, sender=Gallery)
@receiver(post_save, sender=GalleryPermission)
@receiver(post_save, sender=GalleryPhoto)
@receiver(post_delete, sender=Gallery)
@receiver(post_delete, sender=GalleryPermission)
@receiver(post_delete, sender=GalleryPhoto)
def changed(sender, instance, signal, raw=False, update_fields=None, **kwargs):
    if raw or not settings.SOCIAL_PREVIEWS_ENABLED:
        return
    if sender is Gallery:
        if update_fields and not set(update_fields).intersection({
            "cover_image", "cover_zoom", "cover_position_x", "cover_position_y", "cover_fit",
            "visibility", "name", "photographer", "photographer_id", "status", "expires_at",
            "archived_at", "deleted_at",
        }):
            return
        key = instance.public_id
    else:
        if sender is GalleryPhoto:
            if not instance.is_cover and (signal is post_delete or kwargs.get("created")
                                          or (update_fields and "is_cover" not in update_fields)):
                return
        key = Gallery.objects.filter(pk=instance.gallery_id).values_list("public_id", flat=True).first()
    if key:
        enqueue_after_commit(generate, str(key))


@receiver(post_save, sender=Gallery)
def retire_password(sender, instance, raw=False, created=False, update_fields=None, **kwargs):
    # Also cover visibility changes outside the Client Access editor.
    if raw or created or (update_fields is not None and "visibility" not in update_fields):
        return
    if instance.visibility != Gallery.Visibility.PASSWORD:
        from .models import GalleryPassword
        GalleryPassword.objects.filter(gallery_id=instance.pk).delete()

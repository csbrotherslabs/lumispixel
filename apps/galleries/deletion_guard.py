"""Guard shared galleries even while the proposal and execution flags are off."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from .models import Gallery, GalleryDeletionRequest

_REVIEWED = object()


def requires_review(ids, using="default"):
    return Gallery.objects.using(using).filter(pk__in=ids).filter(
        Q(ownership_revision__gt=0) | Q(client_owners__isnull=False)
        | Q(deletion_requests__isnull=False) | Q(ownership_relinquishments__isnull=False)
        | Q(ownership_nominations__status="accepted")
    ).exists()


def require_legacy_selection(galleries):
    """Call after tenant checks and gallery locks, before any cleanup or access change."""
    if requires_review([gallery.pk for gallery in galleries]):
        raise PermissionDenied("Shared galleries require independent deletion review.")


@receiver(pre_delete, sender=Gallery, dispatch_uid="galleries.protect_shared_gallery")
def protect_shared_gallery(sender, instance, using, **kwargs):
    if getattr(instance, "_reviewed_deletion", None) is _REVIEWED:
        return
    # Re-read under lock even for an old instance or an ORM bulk delete.
    locked = Gallery.objects.using(using).select_for_update().filter(pk=instance.pk).first()
    if locked and requires_review([locked.pk], using):
        raise ProtectedError("Shared gallery requires governed deletion.", [locked])


def delete_reviewed_gallery(gallery, proposal):
    if (not transaction.get_connection().in_atomic_block or proposal.gallery_id != gallery.pk
            or not GalleryDeletionRequest.objects.filter(pk=proposal.pk, gallery=gallery,
                gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
                ownership_revision=gallery.ownership_revision, status=GalleryDeletionRequest.Status.EXECUTED,
                events__kind="executed", events__actor_id=gallery.photographer.user_id).exists()):
        raise PermissionDenied
    gallery._reviewed_deletion = _REVIEWED
    try:
        gallery.delete()
    finally:
        del gallery._reviewed_deletion

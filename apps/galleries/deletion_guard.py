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
            or not GalleryDeletionRequest.objects.filter(pk=proposal.pk, gallery=gallery, asset_scope__isnull=True,
                gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
                ownership_revision=gallery.ownership_revision, status=GalleryDeletionRequest.Status.EXECUTED,
                events__kind="executed", events__actor_id=gallery.photographer.user_id).exists()):
        raise PermissionDenied
    gallery._reviewed_deletion = _REVIEWED
    try:
        gallery.delete()
    finally:
        del gallery._reviewed_deletion


@receiver(pre_delete, sender="galleries.GalleryPhoto", dispatch_uid="galleries.protect_photo")
@receiver(pre_delete, sender="galleries.Album", dispatch_uid="galleries.protect_album")
def protect_asset(sender, instance, using, origin, **kwargs):
    # Django propagates the original delete caller through the entire cascade.
    # The parent pre_delete receiver checks every Gallery in the same collector
    # before any deletes. Avoid repeating the roster query for each cascaded child.
    if isinstance(origin, Gallery) or getattr(origin, "model", None) is Gallery:
        return
    if getattr(origin, "_asset_authority", None) is _REVIEWED:
        model, gallery_id, ids = origin._asset_selection
        if sender is model and instance.gallery_id == gallery_id and instance.pk in ids:
            return
    parent = sender._base_manager.using(using).filter(pk=instance.pk).values_list("gallery_id", flat=True).first()
    if parent is None:
        return
    Gallery.objects.using(using).select_for_update().get(pk=parent)
    current = sender._base_manager.using(using).select_for_update().filter(pk=instance.pk).values_list(
        "gallery_id", flat=True).first()
    if current != parent or requires_review([parent], using):
        raise ProtectedError("Protected assets require independent review.", [instance])


def delete_reviewed_assets(gallery, proposal, model):
    from .models import Album, GalleryPhoto
    scope = proposal.asset_scope
    if (not transaction.get_connection().in_atomic_block or not scope
            or {"photos": GalleryPhoto, "albums": Album}.get(scope["kind"]) is not model
            or not GalleryDeletionRequest.objects.filter(pk=proposal.pk, gallery=gallery,
                asset_scope=scope, gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
                ownership_revision=gallery.ownership_revision, status=GalleryDeletionRequest.Status.EXECUTED,
                events__kind="executed", events__actor_id=gallery.photographer.user_id).exists()):
        raise PermissionDenied
    ids = frozenset(scope["ids"])
    _delete_locked_selection(gallery, model, ids)


def delete_studio_photos(gallery, ids):
    from .models import GalleryPhoto
    if not transaction.get_connection().in_atomic_block:
        raise PermissionDenied
    locked = Gallery.objects.select_for_update().get(pk=gallery.pk)
    require_legacy_selection([locked])
    _delete_locked_selection(locked, GalleryPhoto, frozenset(ids))


@transaction.atomic
def _delete_locked_selection(gallery, model, ids):
    target = model.objects.filter(gallery=gallery, pk__in=ids)
    target._asset_selection = (model, gallery.pk, ids)
    target._asset_authority = _REVIEWED
    try:
        _, counts = target.delete()
        if counts.get(model._meta.label) != len(ids):
            raise ProtectedError("Removal selection changed.", [gallery])
    finally:
        del target._asset_authority

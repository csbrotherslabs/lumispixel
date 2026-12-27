"""Protect persisted asset identities, including ORM writes outside workspace views."""
from django.core.exceptions import PermissionDenied
from django.db import models, router, transaction
from django.db.models.fields.files import ImageFieldFile


def protected_fields(model):
    if model._meta.model_name == "galleryphoto":
        return ("gallery_id", "photographer_id", "file")
    return ("gallery_id", "cover_image")


def lock_parents(ids, using):
    from .models import Gallery
    from .deletion_guard import requires_review

    parents = list(Gallery.objects.using(using).select_for_update().filter(
        pk__in=ids).order_by("pk").values_list("pk", flat=True))
    return requires_review(parents, using)


class OriginalFile(ImageFieldFile):
    """FieldFile methods touch storage before calling Model.save(), even with save=False."""

    def delete(self, save=True):
        # All persisted originals go through the durable cleanup ledger.
        if self.name:
            raise PermissionDenied("Use the gallery removal service to delete originals.")

    def save(self, name, content, save=True):
        if self.instance.pk is not None:
            raise PermissionDenied("Upload new originals separately.")
        return super().save(name, content, save=save)


class AssetQuerySet(models.QuerySet):
    def update(self, **kwargs):
        fields = protected_fields(self.model)
        if not any(key in fields or key + "_id" in fields for key in kwargs):
            return super().update(**kwargs)
        # Freeze the original selection. A later insert must not join the write.
        self._for_write = True
        using = self.db
        with transaction.atomic(using=using):
            rows = dict(self.values_list("pk", "gallery_id"))
            if not rows:
                return 0
            parents = set(rows.values())
            destination = kwargs.get("gallery_id", kwargs.get("gallery"))
            if destination is not None:
                destination = getattr(destination, "pk", destination)
                if not isinstance(destination, (int, str)):
                    raise PermissionDenied("Asset transfers require an explicit gallery.")
                parents.add(destination)
            if lock_parents(parents, using):
                raise PermissionDenied("Protected asset identity cannot be changed.")
            locked = self.model._base_manager.using(using).select_for_update().filter(pk__in=rows)
            if dict(locked.order_by("pk").values_list("pk", "gallery_id")) != rows:
                raise PermissionDenied("Asset selection changed.")
            return super(AssetQuerySet, self.filter(pk__in=rows)).update(**kwargs)

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False,
                    update_fields=None, unique_fields=None):
        if update_conflicts:
            raise PermissionDenied("Asset upserts cannot replace existing content.")
        return super().bulk_create(objs, batch_size=batch_size, ignore_conflicts=ignore_conflicts,
                                   update_fields=update_fields, unique_fields=unique_fields)


class AssetIdentityMixin:
    def save(self, force_insert=False, force_update=False, using=None, update_fields=None):
        fields = protected_fields(type(self))
        if self.pk is None or force_insert or (update_fields is not None and not any(
                key in fields or key + "_id" in fields for key in update_fields)):
            return super().save(force_insert=force_insert, force_update=force_update,
                                using=using, update_fields=update_fields)
        using = using or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            rows = type(self)._base_manager.using(using).filter(pk=self.pk)
            parent = rows.values_list("gallery_id", flat=True).first()
            if parent is not None:
                protected = lock_parents([parent, self.gallery_id], using)
                current = rows.select_for_update().values(*fields).first()
                if not current or current["gallery_id"] != parent:
                    raise PermissionDenied("Asset selection changed.")
                if protected and any(getattr(self, field) != current[field]
                                     or not getattr(getattr(self, field), "_committed", True)
                                     for field in fields):
                    raise PermissionDenied("Protected asset identity cannot be changed.")
            elif not self._state.adding:
                raise PermissionDenied("Removed assets cannot be restored by a stale save.")
            return super().save(force_insert=force_insert, force_update=force_update,
                                using=using, update_fields=update_fields)

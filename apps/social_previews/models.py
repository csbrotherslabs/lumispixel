"""Private object receipts survive hard deletion so cleanup can be retried."""
import uuid

from django.db import models


class Preview(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gallery_uuid = models.UUIDField(db_index=True)
    namespace = models.CharField(max_length=64)
    revision = models.CharField(max_length=64)
    created = models.DateTimeField(auto_now_add=True)
    ready = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("namespace", "gallery_uuid"),
                                    condition=models.Q(ready=True), name="ss1_one_live_cover")
        ]

    @property
    def key(self):
        return f"social-previews/v1/{self.gallery_uuid.hex}/{self.pk.hex}.jpg"


class SharingPreference(models.Model):
    gallery = models.OneToOneField("galleries.Gallery", primary_key=True,
                                   related_name="sharing_preferences", on_delete=models.CASCADE)
    show_title = models.BooleanField(default=True)
    show_cover = models.BooleanField(default=True)
    allow_photo_sharing = models.BooleanField(default=True)
    engagement_visibility = models.JSONField(default=dict, blank=True)
    social_watermark = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class GalleryPassword(models.Model):
    gallery = models.OneToOneField("galleries.Gallery", primary_key=True,
                                   related_name="password_lock", on_delete=models.CASCADE)
    encoded = models.CharField(max_length=256, editable=False)
    window = models.DateTimeField(null=True, editable=False)
    failures = models.JSONField(default=dict, editable=False)

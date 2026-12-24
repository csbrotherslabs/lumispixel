from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator, MaxValueValidator
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
import hashlib
import secrets
import uuid
from pathlib import PurePosixPath

from .asset_integrity import AssetIdentityMixin, AssetQuerySet, OriginalFile
from .storage import gallery_photo_storage
from .media_delivery import signed_media_url


class GalleryQuerySet(models.QuerySet):
    def active(self):
        """Galleries that belong in day-to-day workspace lists."""
        return self.filter(archived_at__isnull=True, deleted_at__isnull=True).exclude(status=Gallery.Status.ARCHIVED)

    def archived(self):
        return self.filter(archived_at__isnull=False, deleted_at__isnull=True)

    def for_photographer(self, photographer):
        from apps.dashboard.tenant_integrity import consistent
        return consistent(self.filter(photographer=photographer))


class Gallery(models.Model):
    assigned_members = models.ManyToManyField(
        "dashboard.StudioMembership", blank=True, related_name="assigned_galleries"
    )
    """A photographer-owned collection prepared for client delivery."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        UPLOADING = "uploading", "Uploading"
        PROCESSING = "processing", "Processing"
        REVIEW = "review", "Review"
        READY = "ready", "Ready"
        PUBLISHED = "published", "Published"
        DELIVERED = "delivered", "Delivered"
        ARCHIVED = "archived", "Archived"
        EXPIRED = "expired", "Expired"

    class Visibility(models.TextChoices):
        PRIVATE = "private", "Private"
        PASSWORD = "password", "Password protected"
        PUBLIC = "public", "Public"

    class DesignTemplate(models.TextChoices):
        KIMONO_STANDARD_FILTERABLE = "kimono_standard_filterable", "Standard Filterable"
        KIMONO_STORY = "kimono_story", "Story"
        KIMONO_MASONRY = "kimono_masonry", "Masonry"
        CINEMATIC = "cinematic", "Cinematic"

    class CoverHeight(models.TextChoices):
        COMPACT = "compact", "Compact"
        IMMERSIVE = "immersive", "Immersive"
        FULLSCREEN = "fullscreen", "Full screen"

    class CoverFit(models.TextChoices):
        COVER = "cover", "Fill the hero"
        CONTAIN = "contain", "Show entire image"

    class ArchiveReason(models.TextChoices):
        COMPLETED = "completed", "Project Completed"
        EXPIRED = "expired", "Gallery Expired"
        CLIENT_REQUESTED = "client_requested", "Client Requested"
        STORAGE = "storage", "Storage Management"
        DUPLICATE = "duplicate", "Duplicate Gallery"
        OTHER = "other", "Other"

    class RetentionType(models.TextChoices):
        INDEFINITE = "indefinite", "Retained Indefinitely"
        UNTIL_DATE = "until_date", "Retained Until Date"
        SCHEDULED = "scheduled", "Scheduled for Deletion"
        DELETION_PENDING = "deletion_pending", "Deletion Pending"

    ownership_revision = models.PositiveBigIntegerField(default=0, editable=False)
    public_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    photographer = models.ForeignKey(
        "accounts.PhotographerProfile", on_delete=models.PROTECT, related_name="galleries"
    )
    client = models.ForeignKey(
        "clients.Client", on_delete=models.SET_NULL, related_name="galleries", blank=True, null=True
    )
    booking = models.ForeignKey(
        "clients.ClientSession", on_delete=models.SET_NULL, related_name="galleries", blank=True, null=True
    )
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220)
    description = models.TextField(blank=True)
    event_date = models.DateField(blank=True, null=True)
    cover_image = models.ImageField(upload_to="galleries/covers/%Y/%m/", blank=True)
    cover_height = models.CharField(max_length=12, choices=CoverHeight.choices, default=CoverHeight.IMMERSIVE)
    cover_fit = models.CharField(max_length=8, choices=CoverFit.choices, default=CoverFit.COVER)
    cover_zoom = models.PositiveSmallIntegerField(default=100, validators=[MinValueValidator(100), MaxValueValidator(300)])
    cover_position_x = models.PositiveSmallIntegerField(default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    cover_position_y = models.PositiveSmallIntegerField(default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    visibility = models.CharField(max_length=20, choices=Visibility.choices, default=Visibility.PRIVATE)
    design_template = models.CharField(max_length=48, choices=DesignTemplate.choices, default=DesignTemplate.KIMONO_STANDARD_FILTERABLE)
    story_title = models.CharField(max_length=160, blank=True)
    story_description = models.TextField(blank=True)
    story_quote = models.TextField(blank=True)
    image_count = models.PositiveIntegerField(default=0)
    favorite_count = models.PositiveIntegerField(default=0)
    download_count = models.PositiveIntegerField(default=0)
    storage_used = models.PositiveBigIntegerField(default=0, help_text="Storage used in bytes.")
    published_at = models.DateTimeField(blank=True, null=True)
    expires_at = models.DateTimeField(blank=True, null=True)
    archived_at = models.DateTimeField(blank=True, null=True)
    archived_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="archived_galleries")
    archive_reason = models.CharField(max_length=24, choices=ArchiveReason.choices, blank=True)
    previous_status = models.CharField(max_length=20, choices=Status.choices, blank=True)
    retention_type = models.CharField(max_length=24, choices=RetentionType.choices, default=RetentionType.INDEFINITE)
    retention_until = models.DateField(blank=True, null=True)
    scheduled_deletion_at = models.DateTimeField(blank=True, null=True)
    deleted_at = models.DateTimeField(blank=True, null=True, help_text="Soft-deletion marker used before permanent removal.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = GalleryQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["photographer", "slug"], name="gallery_owner_slug_unique"),
            models.CheckConstraint(
                condition=Q(expires_at__isnull=True) | Q(published_at__isnull=True) | Q(expires_at__gt=models.F("published_at")),
                name="gallery_expiry_after_publish",
            ),
        ]
        indexes = [models.Index(fields=["-storage_used","-id"], name="iw3_gallery_storage_idx"), 
            models.Index(fields=["photographer", "status", "-created_at"], name="gallery_owner_status_created"),
            models.Index(fields=["photographer", "deleted_at", "archived_at", "-created_at"], name="gallery_owner_active_date"),
        ]

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None):
        # Roster transactions advance this counter with an atomic F() update.
        # A stale workspace form must never write its earlier revision back.
        if self.pk is not None and not self._state.adding and not force_insert:
            if update_fields is None:
                deferred = self.get_deferred_fields()
                update_fields = {field.name for field in self._meta.concrete_fields
                                 if not field.primary_key and not field.generated
                                 and field.attname not in deferred and field.name != "ownership_revision"}
                # A general workspace save must not overwrite a concurrent review
                # or asset removal. Dedicated commands name their fields explicitly.
                from django.db import router, transaction
                from .deletion_guard import requires_review
                using = using or router.db_for_write(type(self), instance=self)
                with transaction.atomic(using=using):
                    type(self).objects.using(using).select_for_update().only("pk").get(pk=self.pk)
                    if requires_review([self.pk], using):
                        update_fields.difference_update({
                            "retention_until", "retention_type", "scheduled_deletion_at",
                            "image_count", "storage_used", "photographer", "deleted_at",
                        })
                    return super().save(force_update=force_update, using=using, update_fields=update_fields)
            elif "ownership_revision" in update_fields:
                raise ValueError("Only roster transactions may update ownership_revision.")
        return super().save(force_insert=force_insert, force_update=force_update,
                            using=using, update_fields=update_fields)

    def clean(self):
        errors = {}
        if self.client_id and self.photographer_id and self.client.photographer_id != self.photographer_id:
            errors["client"] = "Choose a client belonging to this photographer."
        if self.booking_id:
            if self.photographer_id and self.booking.photographer_id != self.photographer_id:
                errors["booking"] = "Choose a booking belonging to this photographer."
            if self.client_id and self.booking.client_id != self.client_id:
                errors["booking"] = "Choose a booking belonging to this gallery client."
        if errors:
            raise ValidationError(errors)

    @property
    def cover_delivery_url(self):
        """Compact workspace cover, retaining selected-photo precedence."""
        photo = self.photos.filter(is_cover=True).exclude(file="").first()
        if photo:
            return photo.thumbnail_url
        return self.cover_mobile_url

    @property
    def cover_mobile_url(self):
        if not self.cover_image:
            return ""
        from .cover_derivatives import cover_media_name
        return signed_media_url(cover_media_name(self), variant="thumbnail")

    @property
    def cover_desktop_url(self):
        if not self.cover_image:
            return ""
        from .cover_derivatives import cover_media_name
        return signed_media_url(cover_media_name(self), variant="preview")

    def __str__(self):
        return self.name


class GalleryArchivePolicy(models.Model):
    """Owner-scoped archive defaults; storage-provider neutral by design."""

    photographer = models.OneToOneField("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="gallery_archive_policy")
    archive_delivered = models.BooleanField(default=False)
    archive_after_expiration = models.BooleanField(default=True)
    inactivity_days = models.PositiveIntegerField(blank=True, null=True)
    default_retention_days = models.PositiveIntegerField(default=365)
    warn_before_deletion = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)


class GalleryActivityQuerySet(models.QuerySet):
    def for_photographer(self, photographer):
        from apps.dashboard.tenant_integrity import consistent
        return consistent(self.filter(photographer=photographer))


class GalleryActivity(models.Model):
    """An immutable, photographer-owned audit entry for a gallery workflow."""

    class ActorType(models.TextChoices):
        PHOTOGRAPHER = "photographer", "Photographer"
        CLIENT = "client", "Client"
        SYSTEM = "system", "System"

    class EventType(models.TextChoices):
        GALLERY_CREATED = "gallery_created", "Gallery created"
        GALLERY_UPDATED = "gallery_updated", "Gallery updated"
        GALLERY_PUBLISHED = "gallery_published", "Gallery published"
        GALLERY_ARCHIVED = "gallery_archived", "Gallery archived"
        PHOTOS_UPLOADED = "photos_uploaded", "Photos uploaded"
        PHOTOS_DELETED = "photos_deleted", "Photos deleted"
        ALBUM_CREATED = "album_created", "Album created"
        ALBUM_UPDATED = "album_updated", "Album updated"
        AI_STARTED = "ai_started", "AI processing started"
        AI_COMPLETED = "ai_completed", "AI processing completed"
        CLIENT_INVITED = "client_invited", "Client invited"
        CLIENT_VIEWED = "client_viewed", "Client viewed gallery"
        CLIENT_FAVORITED = "client_favorited", "Client favorited a photo"
        CLIENT_COMMENTED = "client_commented", "Client commented"
        PHOTO_DOWNLOADED = "photo_downloaded", "Photo downloaded"
        GALLERY_DOWNLOADED = "gallery_downloaded", "Gallery downloaded"
        GALLERY_SHARED = "gallery_shared", "Gallery shared"
        STORE_ORDER_CREATED = "store_order_created", "Store order created"
        PAYMENT_CHANGED = "payment_changed", "Payment status changed"
        PERMISSION_CHANGED = "permission_changed", "Permission changed"
        SETTINGS_CHANGED = "settings_changed", "Settings changed"

    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="gallery_activity")
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="activity")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="gallery_activity", blank=True, null=True)
    actor_type = models.CharField(max_length=20, choices=ActorType.choices, default=ActorType.SYSTEM)
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    related_object_type = models.CharField(max_length=40, blank=True)
    related_object_id = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = GalleryActivityQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["photographer", "gallery", "-created_at"], name="activity_owner_gallery_date"),
            models.Index(fields=["gallery", "event_type", "-created_at"], name="activity_gallery_type_date"),
        ]

    def clean(self):
        if self.gallery_id and self.photographer_id and self.gallery.photographer_id != self.photographer_id:
            raise ValidationError({"gallery": "Activity and gallery must have the same photographer."})


class GalleryAnalyticsEventQuerySet(models.QuerySet):
    def for_photographer(self, photographer):
        from apps.dashboard.tenant_integrity import consistent
        return consistent(self.filter(photographer=photographer))

    def for_gallery(self, gallery):
        return self.filter(gallery=gallery, photographer=gallery.photographer)


class GalleryAnalyticsEvent(models.Model):
    """Privacy-conscious, append-only events used for first-party gallery reporting."""

    class EventType(models.TextChoices):
        VIEW = "view", "Gallery view"
        PHOTO_VIEW = "photo_view", "Photo view"
        DOWNLOAD = "download", "Photo download"
        GALLERY_DOWNLOAD = "gallery_download", "Full gallery download"
        FAVORITE = "favorite", "Favorite"
        COMMENT = "comment", "Comment"
        SHARE = "share", "Share"
        PURCHASE = "purchase", "Purchase"

    class Device(models.TextChoices):
        DESKTOP = "desktop", "Desktop"
        MOBILE = "mobile", "Mobile"
        TABLET = "tablet", "Tablet"
        UNKNOWN = "unknown", "Unknown"

    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="gallery_analytics_events")
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="analytics_events")
    visitor_identifier = models.CharField(max_length=64, blank=True, help_text="Opaque, application-generated identifier only.")
    authenticated_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="gallery_analytics_events")
    session_identifier = models.CharField(max_length=64, blank=True)
    event_type = models.CharField(max_length=24, choices=EventType.choices)
    related_photo = models.ForeignKey("GalleryPhoto", on_delete=models.SET_NULL, blank=True, null=True, related_name="analytics_events")
    related_album = models.ForeignKey("Album", on_delete=models.SET_NULL, blank=True, null=True, related_name="analytics_events")
    device_category = models.CharField(max_length=12, choices=Device.choices, default=Device.UNKNOWN)
    source = models.CharField(max_length=24, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)

    objects = GalleryAnalyticsEventQuerySet.as_manager()

    class Meta:
        ordering = ["-occurred_at", "-pk"]
        indexes = [
            models.Index(fields=["photographer", "gallery", "-occurred_at"], name="analytics_owner_gallery_date"),
            models.Index(fields=["gallery", "event_type", "-occurred_at"], name="analytics_gallery_type_date"),
            models.Index(fields=["gallery", "visitor_identifier", "-occurred_at"], name="analytics_gallery_visitor"),
        ]

    def clean(self):
        if self.gallery_id and self.photographer_id and self.gallery.photographer_id != self.photographer_id:
            raise ValidationError({"gallery": "Analytics event and gallery must have the same photographer."})
        if self.related_photo_id and self.related_photo.gallery_id != self.gallery_id:
            raise ValidationError({"related_photo": "Photo must belong to this gallery."})
        if self.related_album_id and self.related_album.gallery_id != self.gallery_id:
            raise ValidationError({"related_album": "Album must belong to this gallery."})


GALLERY_PHOTO_EXTENSIONS = {
    ".jpg": ".jpg",
    ".jpeg": ".jpg",
    ".png": ".png",
    ".webp": ".webp",
}


def gallery_photo_path(instance, filename):
    """Return an immutable object name; preserve the user-facing name separately."""
    suffix = GALLERY_PHOTO_EXTENSIONS.get(PurePosixPath(filename).suffix.lower(), "")
    if getattr(settings, "GALLERY_UAT_ISOLATED", False) is True and settings.GALLERY_STORAGE_BACKEND == "local":
        return f"galleries/{instance.photographer_id}/{instance.gallery_id}/originals/{uuid.uuid4().hex}{suffix}"
    return (
        f"galleries/{instance.photographer_id}/{instance.gallery_id}/"
        f"{uuid.uuid4().hex}{suffix}"
    )


class GalleryPhotoQuerySet(AssetQuerySet):
    def for_photographer(self, photographer):
        from apps.dashboard.tenant_integrity import consistent
        return consistent(self.filter(photographer=photographer))


class GalleryPhoto(AssetIdentityMixin, models.Model):
    """Private original stored in DigitalOcean Spaces when USE_SPACES is enabled."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        UPLOADING = "uploading", "Uploading"
        PAUSED = "paused", "Paused"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="photos")
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="gallery_photos")
    file = models.ImageField(storage=gallery_photo_storage, upload_to=gallery_photo_path, validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])])
    file.attr_class = OriginalFile
    original_name = models.CharField(max_length=255)
    file_size = models.PositiveBigIntegerField(default=0)
    multipart_upload = models.OneToOneField("GalleryMultipartUpload", on_delete=models.SET_NULL, blank=True, null=True, related_name="photo")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    is_cover = models.BooleanField(default=False)
    is_visible = models.BooleanField(default=True)
    error_message = models.CharField(max_length=300, blank=True)
    upload_queue_dismissed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = GalleryPhotoQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["photographer", "status", "-created_at"], name="photo_owner_status_created"),
            models.Index(fields=["file"], name="iw10_photo_file_idx"),
            models.Index(fields=["gallery", "status", "is_visible", "-created_at"], name="photo_gallery_visible_date"),
        ]

    def clean(self):
        if self.gallery_id and self.photographer_id and self.gallery.photographer_id != self.photographer_id:
            raise ValidationError({"gallery": "Gallery must belong to this photographer."})

    def owned_file_name(self):
        """Never issue access to a storage key outside this photo's gallery."""
        from .object_keys import validate_gallery_record_name
        from django.core.exceptions import SuspiciousFileOperation
        if not self.file or not self.gallery_id or not self.photographer_id or self.photographer_id != self.gallery.photographer_id:
            raise SuspiciousFileOperation("Photo ownership is inconsistent.")
        return validate_gallery_record_name(self.file.name, photographer_id=self.photographer_id, gallery_id=self.gallery_id)

    def open_owned_file(self, mode="rb"):
        self.owned_file_name()
        return self.file.open(mode)

    def _signed_delivery(self, variant):
        from django.core.exceptions import SuspiciousFileOperation
        try:
            name = self.owned_file_name()
        except SuspiciousFileOperation:
            return ""
        return signed_media_url(name, variant=variant)

    @property
    def delivery_url(self):
        """Return a short-lived Cloudflare URL for gallery preview delivery."""
        if not self.file:
            return ""
        return self._signed_delivery("preview")

    @property
    def thumbnail_url(self):
        """Return a short-lived Cloudflare URL for compact gallery thumbnails."""
        if not self.file:
            return ""
        return self._signed_delivery("thumbnail")

    @property
    def card_thumbnail_url(self):
        """Signed 960px gallery-card variant; never the original."""
        return self._signed_delivery("card") if self.file else ""

    @property
    def original_delivery_url(self):
        """Return a short-lived Cloudflare URL for an explicitly requested original."""
        if not self.file:
            return ""
        return self._signed_delivery("original")


class GalleryMultipartUpload(models.Model):
    """Server-owned state for a browser-to-B2 multipart upload."""

    id = models.UUIDField(primary_key=True, default=__import__("uuid").uuid4, editable=False)
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="multipart_uploads")
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="gallery_multipart_uploads")
    object_key = models.CharField(max_length=700, unique=True)
    upload_id = models.TextField()
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    file_size = models.PositiveBigIntegerField()
    completed_at = models.DateTimeField(blank=True, null=True)
    aborted_at = models.DateTimeField(blank=True, null=True)
    last_activity_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["completed_at", "aborted_at", "created_at"], name="multipart_active_created"),
            models.Index(fields=["photographer", "gallery", "completed_at", "aborted_at"], name="multipart_owner_gallery"),
        ]

    def clean(self):
        if self.gallery_id and self.photographer_id and self.gallery.photographer_id != self.photographer_id:
            raise ValidationError({"gallery": "Gallery must belong to this photographer."})


class GalleryStorageDeletion(models.Model):
    """Durable cleanup record for gallery objects whose database owner was deleted."""

    class Backend(models.TextChoices):
        B2 = "b2", "Backblaze B2"
        DEFAULT = "default", "Default storage"

    storage_backend = models.CharField(max_length=20, choices=Backend.choices)
    object_key = models.CharField(max_length=700)
    photographer_id = models.PositiveBigIntegerField(blank=True, null=True)
    gallery_id = models.PositiveBigIntegerField(blank=True, null=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=1000, blank=True)
    last_attempt_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["storage_backend", "object_key"],
                name="gallery_storage_delete_object_unique",
            )
        ]
        indexes = [
            models.Index(fields=["completed_at", "created_at"], name="gallery_storage_delete_pending")
        ]


class AlbumQuerySet(AssetQuerySet):
    def for_photographer(self, photographer):
        from apps.dashboard.tenant_integrity import consistent
        return consistent(self.filter(gallery__photographer=photographer))


class Album(AssetIdentityMixin, models.Model):
    """A curated, ordered collection of photos within a gallery."""

    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        CLIENT_ONLY = "client_only", "Client Only"
        HIDDEN = "hidden", "Hidden"

    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="albums")
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    visibility = models.CharField(max_length=20, choices=Visibility.choices, default=Visibility.CLIENT_ONLY)
    cover_image = models.ImageField(upload_to="galleries/albums/covers/%Y/%m/", blank=True)
    cover_photo = models.ForeignKey(GalleryPhoto, on_delete=models.SET_NULL, related_name="cover_for_albums", blank=True, null=True)
    display_order = models.PositiveIntegerField(default=0)
    photos = models.ManyToManyField(GalleryPhoto, through="AlbumPhoto", related_name="albums", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = AlbumQuerySet.as_manager()

    class Meta:
        ordering = ["display_order", "-updated_at"]
        constraints = [models.UniqueConstraint(fields=["gallery", "name"], name="album_gallery_name_unique")]
        indexes = [models.Index(fields=["gallery", "visibility", "display_order"], name="album_gallery_visibility_order")]

    def clean(self):
        if self.cover_photo_id and self.gallery_id and self.cover_photo.gallery_id != self.gallery_id:
            raise ValidationError({"cover_photo": "Cover photo must belong to this album's gallery."})

    def __str__(self):
        return self.name


class AlbumPhoto(models.Model):
    album = models.ForeignKey(Album, on_delete=models.CASCADE, related_name="album_photos")
    photo = models.ForeignKey(GalleryPhoto, on_delete=models.CASCADE, related_name="album_memberships")
    position = models.PositiveIntegerField(default=0)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "added_at"]
        constraints = [models.UniqueConstraint(fields=["album", "photo"], name="album_photo_unique")]
        indexes = [models.Index(fields=["album", "position"], name="album_photo_position")]

    def clean(self):
        if self.album_id and self.photo_id and self.album.gallery_id != self.photo.gallery_id:
            raise ValidationError({"photo": "Photo and album must belong to the same gallery."})


class GalleryPermission(models.Model):
    """The gallery-wide client access policy, kept separate from presentation data."""

    class Watermark(models.TextChoices):
        NONE = "none", "None"
        PREVIEW = "preview", "Preview Only"
        ALL = "all", "All Images"

    gallery = models.OneToOneField(Gallery, on_delete=models.CASCADE, related_name="permissions")
    view_gallery = models.BooleanField(default=True)
    download_images = models.BooleanField(default=True)
    download_originals = models.BooleanField(default=False)
    favorite_photos = models.BooleanField(default=True)
    comment = models.BooleanField(default=False)
    share_gallery = models.BooleanField(default=True)
    purchase_prints = models.BooleanField(default=False)
    automatic_gallery_lock = models.BooleanField(default=False)
    download_expires_at = models.DateTimeField(blank=True, null=True)
    watermark = models.CharField(max_length=12, choices=Watermark.choices, default=Watermark.PREVIEW)
    watermark_density = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1), MaxValueValidator(5)])
    updated_at = models.DateTimeField(auto_now=True)


class GalleryPhotoComment(models.Model):
    """A client or studio comment attached to a gallery photo."""

    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="photo_comments")
    photo = models.ForeignKey("GalleryPhoto", on_delete=models.CASCADE, related_name="client_comments")
    invitation = models.ForeignKey("GalleryInvitation", on_delete=models.CASCADE, related_name="photo_comments", blank=True, null=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="gallery_photo_comments")
    body = models.TextField(max_length=2000)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="replies")
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_studio_comment(self):
        return not self.invitation_id or bool(self.parent_id)

    @property
    def display_author(self):
        if self.is_studio_comment:
            return (self.author.full_name or "Photographer") if self.author else "Photographer"
        return self.invitation.client_name or "Guest"

    @property
    def display_initials(self):
        parts = self.display_author.split()
        return "".join(part[0] for part in (parts[:1] + parts[-1:] if len(parts) > 1 else parts))[:2].upper() or "G"

    class Meta:
        ordering = ["created_at", "pk"]

    def clean(self):
        if self.parent_id and (self.parent.photo_id != self.photo_id or self.parent.gallery_id != self.gallery_id or self.parent.parent_id):
            raise ValidationError({"parent": "Replies must reference a top-level comment on the same photo."})
        if self.photo_id and self.photo.gallery_id != self.gallery_id:
            raise ValidationError({"photo": "Comment photo must belong to this gallery."})
        if self.invitation_id and self.invitation.gallery_id != self.gallery_id:
            raise ValidationError({"invitation": "Comment invitation must belong to this gallery."})


class GalleryPhotoCommentReaction(models.Model):
    comment = models.ForeignKey(GalleryPhotoComment, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="photo_comment_reactions")
    value = models.SmallIntegerField(choices=[(1, "Like"), (-1, "Dislike")])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["comment", "user"], name="photo_comment_user_reaction"),
            models.CheckConstraint(condition=models.Q(value__in=[-1, 1]), name="photo_comment_reaction_value"),
        ]


class GallerySettings(models.Model):
    """Presentation, download, preference, and discovery settings for a gallery."""

    class WatermarkPosition(models.TextChoices):
        CENTER = "center", "Center"
        TOP_LEFT = "top_left", "Top left"
        TOP_RIGHT = "top_right", "Top right"
        BOTTOM_LEFT = "bottom_left", "Bottom left"
        BOTTOM_RIGHT = "bottom_right", "Bottom right"

    class Theme(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"
        EDITORIAL = "editorial", "Editorial"

    gallery = models.OneToOneField(Gallery, on_delete=models.CASCADE, related_name="settings")
    studio_logo = models.ImageField(upload_to="galleries/branding/%Y/%m/", blank=True)
    accent_color = models.CharField(max_length=7, default="#B42328")
    watermark_position = models.CharField(max_length=20, choices=WatermarkPosition.choices, default=WatermarkPosition.BOTTOM_RIGHT)
    theme = models.CharField(max_length=20, choices=Theme.choices, default=Theme.LIGHT)
    allow_downloads = models.BooleanField(default=True)
    allow_original_downloads = models.BooleanField(default=False)
    zip_downloads = models.BooleanField(default=True)
    download_limit = models.PositiveIntegerField(blank=True, null=True)
    enable_favorites = models.BooleanField(default=True)
    enable_comments = models.BooleanField(default=False)
    enable_slideshow = models.BooleanField(default=True)
    show_exif_data = models.BooleanField(default=False)
    show_file_names = models.BooleanField(default=False)
    gallery_url = models.SlugField(max_length=220)
    meta_title = models.CharField(max_length=70, blank=True)
    meta_description = models.CharField(max_length=160, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class GalleryStore(models.Model):
    draft_catalog = models.JSONField(null=True, editable=False)
    published_catalog = models.JSONField(null=True, editable=False)
    gallery = models.OneToOneField(Gallery, on_delete=models.CASCADE, related_name="store")
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="gallery_stores")
    enabled = models.BooleanField(default=False)
    name = models.CharField(max_length=160, blank=True)
    message = models.TextField(blank=True)
    currency = models.CharField(max_length=3, default="USD")
    collect_sales_tax = models.BooleanField(default=False)
    expires_at = models.DateTimeField(blank=True, null=True)
    minimum_order_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    digital_delivery_enabled = models.BooleanField(default=True)
    delivery_message = models.CharField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.gallery_id and self.photographer_id and self.gallery.photographer_id != self.photographer_id:
            raise ValidationError({"gallery": "Store and gallery must have the same photographer."})


class StoreProduct(models.Model):
    class ProductType(models.TextChoices):
        DIGITAL = "digital_download", "Digital Download"
        GALLERY = "full_gallery_download", "Full Gallery Download"
        PRINT = "print", "Print"
        CANVAS = "canvas", "Canvas"
        FRAMED = "framed_print", "Framed Print"
        ALBUM = "photo_album", "Photo Album"
    class Fulfillment(models.TextChoices):
        DIGITAL = "digital", "Digital delivery"
        PHYSICAL = "physical", "Physical fulfillment"
    class Resolution(models.TextChoices):
        WEB = "web", "Web size"
        HIGH = "high", "High resolution"
        ORIGINAL = "original", "Original"
    store = models.ForeignKey(GalleryStore, on_delete=models.CASCADE, related_name="products")
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="store_products")
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="store_products")
    name = models.CharField(max_length=180)
    product_type = models.CharField(max_length=30, choices=ProductType.choices)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="galleries/products/%Y/%m/", blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    sale_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    fulfillment = models.CharField(max_length=12, choices=Fulfillment.choices, default=Fulfillment.DIGITAL)
    download_resolution = models.CharField(max_length=12, choices=Resolution.choices, blank=True)
    maximum_download_count = models.PositiveIntegerField(blank=True, null=True)
    active = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ["display_order", "name"]
    def clean(self):
        errors = {}
        if self.sale_price is not None and self.price is not None and self.sale_price >= self.price:
            errors["sale_price"] = "Sale price must be lower than the regular price."
        if self.store_id and (self.gallery_id != self.store.gallery_id or self.photographer_id != self.store.photographer_id):
            errors["store"] = "Product ownership must match its store."
        if errors: raise ValidationError(errors)


class ProductVariant(models.Model):
    product = models.ForeignKey(StoreProduct, on_delete=models.CASCADE, related_name="variants")
    name = models.CharField(max_length=100)
    price_adjustment = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    active = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=0)
    class Meta:
        ordering = ["display_order", "name"]
        constraints = [models.UniqueConstraint(fields=["product", "name"], name="store_product_variant_unique")]


class GalleryOrder(models.Model):
    class Status(models.TextChoices):
        PENDING="pending", "Pending"
        PAID="paid", "Paid"
        PROCESSING="processing", "Processing"
        COMPLETED="completed", "Completed"
        CANCELLED="cancelled", "Cancelled"
        REFUNDED="refunded", "Refunded"
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="gallery_orders")
    gallery = models.ForeignKey(Gallery, on_delete=models.PROTECT, related_name="orders")
    store = models.ForeignKey(GalleryStore, on_delete=models.PROTECT, related_name="orders")
    order_number = models.CharField(max_length=30, unique=True)
    customer_name = models.CharField(max_length=160)
    customer_email = models.EmailField()
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    payment_status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    fulfillment_status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    internal_notes = models.TextField(blank=True)
    activity_history = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta: ordering = ["-created_at"]
    def clean(self):
        if self.store_id and (self.gallery_id != self.store.gallery_id or self.photographer_id != self.store.photographer_id):
            raise ValidationError({"store": "Order ownership must match its store."})


class GalleryOrderItem(models.Model):
    order = models.ForeignKey(GalleryOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(StoreProduct, on_delete=models.SET_NULL, blank=True, null=True, related_name="order_items")
    variant = models.ForeignKey(ProductVariant, on_delete=models.SET_NULL, blank=True, null=True, related_name="order_items")
    product_name = models.CharField(max_length=180)
    selected_photos = models.ManyToManyField(GalleryPhoto, blank=True, related_name="order_items")
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)


class DiscountCode(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE="percentage", "Percentage"
        FIXED="fixed", "Fixed amount"
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="discount_codes")
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="discount_codes")
    code = models.CharField(max_length=40)
    discount_type = models.CharField(max_length=12, choices=DiscountType.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    minimum_order = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    starts_at = models.DateTimeField(blank=True, null=True)
    expires_at = models.DateTimeField(blank=True, null=True)
    usage_limit = models.PositiveIntegerField(blank=True, null=True)
    times_used = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    class Meta:
        ordering = ["-active", "code"]
        constraints = [models.UniqueConstraint(fields=["gallery", "code"], name="gallery_discount_code_unique")]
    def clean(self):
        if self.gallery_id and self.photographer_id and self.gallery.photographer_id != self.photographer_id:
            raise ValidationError({"gallery": "Discount and gallery must have the same photographer."})
        if self.discount_type == self.DiscountType.PERCENTAGE and self.amount > 100:
            raise ValidationError({"amount": "Percentage cannot exceed 100."})


class GalleryInvitation(models.Model):
    """An email invitee that may be saved before secure access is sent."""

    class Status(models.TextChoices):
        NOT_SENT = "not_sent", "Not sent"
        PENDING = "pending", "Sent"
        ACTIVE = "active", "Accepted"
        DISABLED = "disabled", "Disabled"

    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="invitations")
    client_name = models.CharField(max_length=160)
    email = models.EmailField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    invited_at = models.DateTimeField(auto_now_add=True)
    last_access_at = models.DateTimeField(blank=True, null=True)
    resent_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-invited_at"]
        constraints = [models.UniqueConstraint(fields=["gallery", "email"], name="gallery_invitation_email_unique")]


class AccessToken(models.Model):
    """Revocable access credential. Only a SHA-256 digest is persisted."""

    invitation = models.ForeignKey(GalleryInvitation, on_delete=models.CASCADE, related_name="access_tokens")
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField(blank=True, null=True)
    last_used_at = models.DateTimeField(blank=True, null=True)
    revoked_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(cls, invitation, *, expires_at=None):
        """Create a cryptographically secure token and return it once with its record."""
        raw_token = secrets.token_urlsafe(32)
        record = cls.objects.create(
            invitation=invitation,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            expires_at=expires_at,
        )
        return record, raw_token

    @classmethod
    def digest(cls, raw_token):
        return hashlib.sha256(raw_token.encode()).hexdigest()

class GalleryClientOwner(models.Model):
    """Explicit client decision rights, separate from delivery credentials.

    Ownership records are retained on account removal; an unavailable owner
    must never silently disappear from a future unanimous approval quorum.
    """
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="client_owners")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                             related_name="gallery_ownerships")
    designated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                      null=True, related_name="+")
    designated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["gallery", "user"], name="gallery_client_owner_unique"),
        ]


class GalleryOwnershipNomination(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="ownership_nominations")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gallery_owner_nominations")
    nominated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["gallery", "user"], name="gallery_owner_nomination_unique")]


class GalleryOwnershipRelinquishment(models.Model):
    """Durable request; no automatic authority to remove an owner."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        WITHDRAWN = "withdrawn", "Withdrawn"
        REJECTED = "rejected", "Rejected"
        EXECUTED = "executed", "Executed"
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="ownership_relinquishments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    ownership_revision = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["gallery", "user", "ownership_revision"],
            condition=Q(status="pending"), name="gallery_relinquishment_pending_unique")]


class GalleryOwnershipTransfer(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    request = models.OneToOneField(GalleryOwnershipRelinquishment, on_delete=models.CASCADE, related_name="transfer")
    replacement = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="gallery_transfer_offers")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)


class RemovalRequestQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if "asset_scope" in kwargs:
            raise ValueError("Removal scope is immutable.")
        return super().update(**kwargs)


class GalleryDeletionRequest(models.Model):
    """A proposal only. Keep evidence independently of gallery and account cascades."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending owner decisions"
        REVIEW = "review", "Awaiting photographer review"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"
        REVOKED = "revoked", "Consent withdrawn"
        STALE = "stale", "Ownership changed"
        DECLINED = "declined", "Photographer declined"
        EXECUTED = "executed", "Gallery removed, cleanup queued"

    OPEN_STATES = (Status.PENDING, Status.REVIEW)

    submission_id = models.UUIDField(editable=False)
    gallery = models.ForeignKey(Gallery, null=True, on_delete=models.SET_NULL, related_name="deletion_requests")
    gallery_public_id = models.UUIDField(editable=False)
    cleared_retention_until = models.DateField(null=True, editable=False)
    studio_id = models.PositiveBigIntegerField()
    requester_id = models.UUIDField()
    ownership_revision = models.PositiveBigIntegerField()
    owner_snapshot = models.JSONField(editable=False)
    asset_scope = models.JSONField(null=True, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    closed_at = models.DateTimeField(null=True)

    objects = RemovalRequestQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if self.pk is not None and not kwargs.get("force_insert"):
            if self._state.adding or "asset_scope" in (kwargs.get("update_fields") or ()):
                raise ValueError("Removal scope is immutable.")
            if kwargs.get("update_fields") is None:
                persisted = type(self).objects.values_list("asset_scope", flat=True).get(pk=self.pk)
                if self.asset_scope != persisted:
                    raise ValueError("Removal scope is immutable.")
        return super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["requester_id", "submission_id"], name="gallery_deletion_submission"),
            models.UniqueConstraint(fields=["gallery"], condition=Q(status__in=["pending", "review"]),
                                    name="gallery_deletion_one_open"),
            models.CheckConstraint(condition=(
                Q(status__in=["pending", "review"], closed_at__isnull=True) |
                Q(status__in=["withdrawn", "stale", "rejected", "revoked", "declined", "executed"], closed_at__isnull=False)
            ), name="gallery_deletion_valid_state"),
        ]


class GalleryDeletionEvent(models.Model):
    """Append one event per transition. No media keys, email addresses or free text."""

    class Kind(models.TextChoices):
        OPENED = "opened", "Opened"
        REVIEW = "review", "Awaiting photographer review"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"
        REVOKED = "revoked", "Consent withdrawn"
        STALE = "stale", "Ownership changed"
        DECLINED = "declined", "Photographer declined"
        EXECUTED = "executed", "Gallery removed, cleanup queued"

    request = models.ForeignKey(GalleryDeletionRequest, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    actor_id = models.UUIDField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "kind"], name="gallery_deletion_event_once"),
        ]



class GalleryDeletionDecision(models.Model):
    """One explicit, account-bound response per proposal, retained with the request."""

    class Choice(models.TextChoices):
        APPROVE = "approve", "Approve"
        REJECT = "reject", "Reject"

    request = models.ForeignKey(GalleryDeletionRequest, on_delete=models.PROTECT, related_name="decisions")
    owner_id = models.UUIDField(editable=False)
    choice = models.CharField(max_length=7, choices=Choice.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "owner_id"], name="gallery_deletion_owner_vote"),
            models.CheckConstraint(condition=Q(choice__in=["approve", "reject"]), name="gallery_deletion_choice"),
        ]


from .studio_catalog import CommerceEvent, StudioProduct, StudioProductVariant, StudioPriceList, StudioPrint, StudioPromotion, StudioStorePreset  # noqa: E402,F401

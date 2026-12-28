"""Decisions for already scoped galleries. Never grants access to a gallery."""
from django.utils import timezone


# Writing a new policy must not turn on links, downloads or photo exports.
INITIAL_ACCESS = {"share_gallery": False, "download_images": False}


def initialize_access(gallery):
    """Called inside workspace create/duplicate transactions, never on reads."""
    from .models import GalleryPermission

    return GalleryPermission.objects.get_or_create(gallery_id=gallery.pk, defaults=INITIAL_ACCESS)[0]


def pending_access(gallery):
    """Do not cache an unsaved policy on gallery.permissions via reverse assignment."""
    from .models import GalleryPermission

    return GalleryPermission(gallery_id=gallery.pk, **INITIAL_ACCESS)


def active(gallery, permissions, now):
    return bool(
        permissions and permissions.view_gallery
        and gallery.status in ("published", "delivered")
        and not gallery.archived_at and not gallery.deleted_at
        and (not gallery.expires_at or gallery.expires_at > now)
    )


def allow_link(gallery, permissions):
    return active(gallery, permissions, timezone.now()) and permissions.share_gallery


def preference(gallery, field):
    return getattr(getattr(gallery, "sharing_preferences", None), field, True)


def public_preview(gallery):
    return gallery.visibility == "public" and allow_link(gallery, getattr(gallery, "permissions", None))


def allow_download(gallery, permissions, *, original=False):
    now = timezone.now()
    return bool(
        active(gallery, permissions, now) and permissions.download_images
        and (not permissions.download_expires_at or permissions.download_expires_at > now)
        and permissions.watermark in ("none", "preview", "all")
        and (not original or (permissions.download_originals and permissions.watermark != "all"))
    )


def export_mark(gallery, permissions, *, preview=False):
    """Preview-only marks stay off purchased/downloadable files."""
    if permissions.watermark == "none" or (permissions.watermark == "preview" and not preview):
        return None
    studio = gallery.photographer
    label = (studio.business_name or studio.display_name or "").strip() or "LumisPixel"
    return label[:100], max(1, min(5, permissions.watermark_density))


def photo_share_allowed(gallery, permissions, *, remaining_downloads):
    """After recipient and photo authorization. Reserve quota atomically at export."""
    return (allow_download(gallery, permissions)
            and preference(gallery, "allow_photo_sharing")
            and (remaining_downloads is None or remaining_downloads > 0))

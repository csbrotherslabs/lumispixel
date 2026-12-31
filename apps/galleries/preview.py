"""Presentation data for the private, workspace-authorized gallery preview."""
from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from .engagement import build_toolbar
from .models import GalleryAnalyticsEvent as Event, GalleryPhotoComment
from .views import _client_ready_photos


def preview_toolbar(request, gallery, permissions, config):
    ready = _client_ready_photos(gallery)
    _, toolbar = build_toolbar(request, gallery, ready, ready, permissions, preview=True)
    # Simulate a fresh invitation, including draft galleries. Never issue a token
    # or pass any client download, comment, analytics or sharing URL to the page.
    limit = config.download_limit
    download = bool(
        permissions.view_gallery and permissions.download_images
        and (limit is None or limit > 0)
        and (not permissions.download_expires_at or permissions.download_expires_at > timezone.now())
        and permissions.watermark in ("none", "preview", "all")
    )
    if not download:
        toolbar["activities"] = [
            item for item in toolbar["activities"] if item[0] not in ("downloads", "shares")
        ]
    return toolbar, download


def preview_context(request, gallery, permissions, config, store, photos):
    toolbar, download = preview_toolbar(request, gallery, permissions, config)
    limit = config.download_limit
    ids = [photo.pk for photo in photos]
    kinds = Event.EventType
    rows = Event.objects.filter(
        gallery=gallery, photographer_id=gallery.photographer_id, related_photo_id__in=ids,
    ).order_by().values("related_photo_id").annotate(
        views=Count("pk", filter=Q(event_type=kinds.PHOTO_VIEW)),
        favorites=Count("pk", filter=Q(event_type=kinds.FAVORITE)),
        downloads=Count("pk", filter=Q(event_type=kinds.DOWNLOAD)),
        shares=Count("pk", filter=Q(event_type=kinds.SHARE, source="photo_handoff")),
    )
    totals = {row["related_photo_id"]: row for row in rows}
    comments = dict(GalleryPhotoComment.objects.filter(
        gallery=gallery, photo_id__in=ids,
    ).order_by().values("photo_id").annotate(n=Count("pk")).values_list("photo_id", "n")) if permissions.comment else {}
    for photo in photos:
        row = totals.get(photo.pk, {})
        photo.client_view_count = row.get("views", 0)
        photo.client_download_count = row.get("downloads", 0)
        photo.client_share_count = row.get("shares", 0)
        photo.client_favorite_count = row.get("favorites", 0)
        photo.preview_comment_count = comments.get(photo.pk, 0)
        photo.is_client_favorite = False
    return {
        "preview_toolbar": toolbar,
        "can_favorite": permissions.favorite_photos,
        "can_comment": permissions.comment,
        "can_download": download,
        "can_download_originals": download and permissions.download_originals and permissions.watermark != "all",
        "preview_batch": download and (limit is None or limit >= _client_ready_photos(gallery).count()),
        "preview_store": bool(permissions.purchase_prints and store),
        "preview_share": permissions.share_gallery,
        "photo_exports_disabled": not settings.SOCIAL_PHOTO_EXPORTS_ENABLED,
    }

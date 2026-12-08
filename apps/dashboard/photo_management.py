"""Shared read-only presentation data for bounded workspace photo pages."""
from django.db.models import Count, Q

from apps.dashboard.tenant_integrity import consistent
from apps.galleries.models import GalleryAnalyticsEvent


def prepare_photo_cards(gallery, photos):
    """Attach gallery-wide interaction counts to already-authorized page rows.

    The caller owns pagination and workspace authorization. No full gallery
    evaluation, comment body loading, writes, or cross-request caching.
    Album membership changes do not change the underlying photo metrics.
    """
    if not photos:
        return
    ids = [photo.pk for photo in photos]
    metrics = {row["pk"]: row for row in consistent(
        gallery.photos.filter(pk__in=ids)
    ).order_by().values("pk").annotate(
        client_favorite_count=Count(
            "analytics_events",
            filter=Q(analytics_events__event_type=GalleryAnalyticsEvent.EventType.FAVORITE,
                     analytics_events__gallery_id=gallery.pk,
                     analytics_events__photographer_id=gallery.photographer_id),
            distinct=True,
        ),
        client_download_count=Count(
            "analytics_events",
            filter=Q(analytics_events__event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
                     analytics_events__gallery_id=gallery.pk,
                     analytics_events__photographer_id=gallery.photographer_id),
            distinct=True,
        ),
        client_comment_count=Count(
            "client_comments",
            filter=Q(client_comments__gallery_id=gallery.pk),
            distinct=True,
        ),
    )}
    for photo in photos:
        photo.gallery = gallery
        counts = metrics.get(photo.pk, {})
        for key in ("client_favorite_count", "client_download_count", "client_comment_count"):
            setattr(photo, key, counts.get(key, 0))

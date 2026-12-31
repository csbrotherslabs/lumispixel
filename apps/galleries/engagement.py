"""Counts and history over a gallery already authorized by the delivery view."""
from django.conf import settings
from django.db.models import Count, Max, OuterRef, Q, Subquery

from .models import GalleryAnalyticsEvent as Event, GalleryPhotoComment
from .sharing_policy import allow_download, preference


LABELS = {
    "views": ("Views", "Viewed"),
    "downloads": ("Downloads", "Downloaded"),
    "shares": ("Shares", "Shared"),
    "favorites": ("Favorites", "Favorites"),
    "comments": ("Comments", "Commented"),
}
OPTIONS = {key: "Show total " + key for key in LABELS}
OPTIONS["personal"] = "Allow personal activity filters"


def visibility(prefs):
    values = getattr(prefs, "engagement_visibility", None) or {}
    return {key: values.get(key, True) is True for key in OPTIONS}


def build_toolbar(request, gallery, ready, album_photos, permissions, *, owner=False, preview=False):
    flags = visibility(getattr(gallery, "sharing_preferences", None))
    user = getattr(request, "user", None)
    personal = bool(flags["personal"] and getattr(user, "is_authenticated", False) and user.pk)
    kinds = Event.EventType
    conditions = {
        "views": Q(event_type=kinds.PHOTO_VIEW),
        "downloads": Q(event_type=kinds.DOWNLOAD),
        "shares": Q(event_type=kinds.SHARE, source="photo_handoff"),
        "favorites": Q(event_type=kinds.FAVORITE),
    }
    events = Event.objects.filter(gallery=gallery, photographer_id=gallery.photographer_id)
    comments = GalleryPhotoComment.objects.filter(gallery=gallery)
    ready_ids = ready.order_by().values("pk")
    fields = {key: Count("pk", filter=condition) for key, condition in conditions.items() if flags[key]}
    totals = events.filter(related_photo_id__in=ready_ids).aggregate(**fields) if fields else {}
    if flags["comments"]:
        totals["comments"] = comments.filter(photo_id__in=ready_ids).count()

    mine = {}
    selected = request.GET.get("activity", "")
    if not selected and request.GET.get("favorites") == "1":
        selected = "favorites"
    filtered = album_photos
    if preview:
        # Preview never reads the photographer's personal activity.
        selected = ""
        if personal:
            mine = dict.fromkeys(conditions, 0)
            if permissions.comment:
                mine["comments"] = 0
            if not permissions.favorite_photos:
                mine.pop("favorites")
            if not permissions.download_images:
                mine.pop("downloads")
                mine.pop("shares")
            elif not settings.SOCIAL_PHOTO_EXPORTS_ENABLED or not preference(gallery, "allow_photo_sharing"):
                mine.pop("shares")
    elif personal:
        # Never attribute anonymous browsing or a shared invitation's history to this account.
        my_events = events.filter(authenticated_user_id=user.pk)
        my_comments = comments.filter(author_id=user.pk)
        if owner:
            conditions["favorites"] = Q(event_type="owner_favorite")
        if not permissions.favorite_photos:
            conditions.pop("favorites")
        if not allow_download(gallery, permissions):
            conditions.pop("downloads")
            conditions.pop("shares")
        elif not settings.SOCIAL_PHOTO_EXPORTS_ENABLED or not preference(gallery, "allow_photo_sharing"):
            conditions.pop("shares")
        album_ids = album_photos.order_by().values("pk")
        mine = my_events.filter(related_photo_id__in=album_ids).aggregate(**{
            key: Count("related_photo_id", distinct=True, filter=condition)
            for key, condition in conditions.items()
        })
        if permissions.comment:
            mine["comments"] = my_comments.filter(photo_id__in=album_ids).order_by().values("photo_id").distinct().count()
        if selected in mine:
            if selected == "comments":
                latest = my_comments.filter(photo_id=OuterRef("pk")).order_by().values("photo_id").annotate(
                    stamp=Max("created_at"))
            else:
                latest = my_events.filter(conditions[selected], related_photo_id=OuterRef("pk")).order_by().values(
                    "related_photo_id").annotate(stamp=Max("occurred_at"))
            filtered = album_photos.annotate(last_activity=Subquery(latest.values("stamp"))).filter(
                last_activity__isnull=False).order_by("-last_activity", "pk")
    if selected not in mine:
        selected = ""
    return filtered, {
        "totals": [(key, labels[0], totals[key]) for key, labels in LABELS.items() if key in totals],
        "activities": [(key, LABELS[key][1], mine[key]) for key in
                       ("views", "downloads", "shares", "comments", "favorites") if key in mine],
        "active": selected, "album": request.GET.get("album", ""),
    }

"""First-party gallery event recording and bounded reporting helpers."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, Q, Sum
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, TruncDate
from django.utils import timezone

from .models import AlbumPhoto, GalleryAnalyticsEvent, GalleryOrder


def track_gallery_event(*, gallery, event_type, visitor_identifier="", session_identifier="",
                        user=None, photo=None, album=None, device_category="unknown", source="", metadata=None,
                        occurred_at=None):
    """Record only allow-listed analytics fields; callers should never pass raw PII in metadata."""
    if event_type not in GalleryAnalyticsEvent.EventType.values:
        raise ValueError("Unsupported gallery analytics event type.")
    event = GalleryAnalyticsEvent(
        photographer=gallery.photographer, gallery=gallery,
        visitor_identifier=visitor_identifier[:64], session_identifier=session_identifier[:64],
        authenticated_user=user if getattr(user, "is_authenticated", False) else None,
        event_type=event_type, related_photo=photo, related_album=album,
        device_category=device_category if device_category in GalleryAnalyticsEvent.Device.values else GalleryAnalyticsEvent.Device.UNKNOWN,
        source=source[:24], metadata=metadata or {}, occurred_at=occurred_at or timezone.now(),
    )
    event.full_clean()
    event.save()
    return event


def gallery_analytics_report(*, gallery, compare=False, start=None, end=None, album_id=None, device="", visitor_type="all"):
    """Build a report using a bounded date window and owner-scoped querysets."""
    today = timezone.localdate()
    end = min(end or today, today)
    # Keep date arithmetic safe for extreme or reversed custom ranges.
    start = min(end, start or end - timedelta(days=min(29, end.toordinal() - 1)))
    start = max(start, end - timedelta(days=min(365, end.toordinal() - 1)))
    end_exclusive = end + timedelta(days=1)
    events = GalleryAnalyticsEvent.objects.for_photographer(gallery.photographer).filter(
        gallery=gallery
    )
    if album_id:
        album_photos = AlbumPhoto.objects.filter(album_id=album_id, album__gallery=gallery).values("photo_id")
        events = events.filter(
            Q(related_album_id=album_id) |
            Q(related_album__isnull=True, related_photo_id__in=album_photos,
              event_type__in=[GalleryAnalyticsEvent.EventType.PHOTO_VIEW, GalleryAnalyticsEvent.EventType.SHARE])
        )
    if device in GalleryAnalyticsEvent.Device.values:
        events = events.filter(device_category=device)
    if visitor_type == "client":
        events = events.filter(authenticated_user__isnull=False)
    elif visitor_type == "guest":
        events = events.filter(authenticated_user__isnull=True)

    scoped_events = events
    events = scoped_events.filter(occurred_at__date__gte=start, occurred_at__date__lt=end_exclusive)

    photo_share = Q(event_type=GalleryAnalyticsEvent.EventType.SHARE, source="photo_handoff")
    sharing = events.aggregate(
        total=Count("pk", filter=photo_share),
        sharers=Count("authenticated_user_id", distinct=True, filter=photo_share),
        views=Count("pk", filter=Q(event_type=GalleryAnalyticsEvent.EventType.PHOTO_VIEW)),
    )
    sharing["ratio"] = 100 * sharing["total"] / sharing["views"] if sharing["views"] else None
    sharing["top"] = list(events.filter(
        photo_share, related_photo__gallery=gallery, related_photo__photographer=gallery.photographer,
    ).values("related_photo_id", "related_photo__original_name").annotate(
        shares=Count("pk")).order_by("-shares", "related_photo_id")[:5])

    event_counts = dict(events.values_list("event_type").annotate(total=Count("id")))
    unique_visitors = events.exclude(visitor_identifier="").values("visitor_identifier").distinct().count()
    sessions = events.exclude(session_identifier="").values("session_identifier").distinct().count()
    revenue_value = Cast(
        KeyTextTransform("revenue", "metadata"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    revenue = events.filter(event_type=GalleryAnalyticsEvent.EventType.PURCHASE).aggregate(total=Sum(revenue_value))["total"] or Decimal("0")
    daily_rows = {row["day"]: row for row in events.annotate(day=TruncDate("occurred_at")).values("day").annotate(
        photo_shares=Count("id", filter=photo_share),
        views=Count("id", filter=Q(event_type=GalleryAnalyticsEvent.EventType.VIEW)),
        visitors=Count("visitor_identifier", distinct=True, filter=~Q(visitor_identifier="")),
        downloads=Count("id", filter=Q(event_type__in=[GalleryAnalyticsEvent.EventType.DOWNLOAD, GalleryAnalyticsEvent.EventType.GALLERY_DOWNLOAD])),
        favorites=Count("id", filter=Q(event_type=GalleryAnalyticsEvent.EventType.FAVORITE)),
    ).order_by("day")}
    days, cursor = [], start
    while cursor <= end:
        row = daily_rows.get(cursor, {})
        days.append({"photo_shares": row.get("photo_shares", 0), "date": cursor.isoformat(), "label": cursor.strftime("%b %d"), "views": row.get("views", 0), "visitors": row.get("visitors", 0), "downloads": row.get("downloads", 0), "favorites": row.get("favorites", 0)})
        cursor += timedelta(days=1)

    popular = list(events.filter(related_photo__isnull=False).values("related_photo_id", "related_photo__original_name", "related_album__name").annotate(
        views=Count("id", filter=Q(event_type=GalleryAnalyticsEvent.EventType.PHOTO_VIEW)),
        favorites=Count("id", filter=Q(event_type=GalleryAnalyticsEvent.EventType.FAVORITE)),
        downloads=Count("id", filter=Q(event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD)),
        purchases=Count("id", filter=Q(event_type=GalleryAnalyticsEvent.EventType.PURCHASE)),
    ).order_by("-views", "-favorites")[:10])
    recent = list(events.filter(event_type__in=["favorite", "comment", "share", "download", "purchase"]).select_related("related_photo", "authenticated_user")[:8])
    device_counts = dict(events.values_list("device_category").annotate(total=Count("id")))
    source_counts = dict(events.exclude(source="").values_list("source").annotate(total=Count("id")))
    client_count = events.filter(authenticated_user__isnull=False).values("visitor_identifier").distinct().count()
    returning = events.exclude(visitor_identifier="").values("visitor_identifier").annotate(visits=Count("session_identifier", distinct=True)).filter(visits__gt=1).count()
    total_downloads = event_counts.get("download", 0) + event_counts.get("gallery_download", 0)
    paid_orders = GalleryOrder.objects.filter(gallery=gallery, payment_status__in=[GalleryOrder.Status.PAID, GalleryOrder.Status.COMPLETED], created_at__date__range=(start, end))
    order_revenue = paid_orders.aggregate(total=Sum("total"))["total"] or revenue
    order_count = paid_orders.count()
    previous = None
    length = (end - start).days + 1
    if compare and start.toordinal() > length:
        first = start - timedelta(days=length)
        kind = GalleryAnalyticsEvent.EventType
        previous = scoped_events.filter(occurred_at__date__gte=first, occurred_at__date__lt=start).aggregate(
            views=Count("id", filter=Q(event_type=kind.VIEW)),
            visitors=Count("visitor_identifier", distinct=True, filter=~Q(visitor_identifier="")),
            downloads=Count("id", filter=Q(event_type__in=[kind.DOWNLOAD, kind.GALLERY_DOWNLOAD])),
            favorites=Count("id", filter=Q(event_type=kind.FAVORITE)),
        )
        previous.update(start=first, end=start - timedelta(days=1))
    return {"photo_sharing": sharing, "start": start, "end": end, "previous": previous, "events": events, "days": days, "popular": popular, "recent": recent,
            "counts": {"views": event_counts.get("view", 0), "visitors": unique_visitors, "downloads": total_downloads,
                       "favorites": event_counts.get("favorite", 0), "shares": event_counts.get("share", 0), "revenue": order_revenue},
            "visitor": {"new": max(unique_visitors-returning, 0), "returning": returning, "client": client_count,
                        "guest": max(unique_visitors-client_count, 0), "sessions": sessions},
            "download": {"individual": event_counts.get("download", 0), "gallery": event_counts.get("gallery_download", 0)},
            "store": {"revenue": order_revenue, "orders": order_count, "average": order_revenue/order_count if order_count else Decimal("0"),
                      "conversion": (order_count/unique_visitors*100) if unique_visitors else 0},
            "devices": device_counts, "sources": source_counts, "has_data": events.exists()}

def gallery_metrics(report):
    previous = report.get("previous")
    for key, title, icon in (
        ("views", "Total views", "eye"), ("visitors", "Unique visitors", "people"),
        ("favorites", "Favorites", "heart"), ("downloads", "Downloads", "cloud-arrow-down"),
    ):
        current = report["counts"][key]
        change = ""
        if previous:
            base = previous[key]
            if current == base:
                change = "0%"
            elif not base:
                change = "New"
            else:
                change = f"{(current - base) * 100 / base:+.1f}%"
        yield title, icon, current, change

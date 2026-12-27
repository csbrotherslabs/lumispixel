"""Read-only overview for a gallery already resolved by _accessible_galleries."""
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.utils import timezone


def expiry_notice(expires_at, now):
    if not expires_at:
        return ""
    if expires_at <= now:
        return "Gallery access has expired"
    days = (timezone.localdate(expires_at) - timezone.localdate(now)).days
    if days > 7:
        return ""
    if not days:
        return "Gallery expires today"
    return "Gallery expires tomorrow" if days == 1 else f"Gallery expires in {days} days"


def hero_context(request, gallery):
    from apps.galleries.models import GalleryPhoto

    access = request.studio_access
    if gallery.photographer_id != request.studio.pk or access.studio.pk != request.studio.pk:
        raise PermissionDenied
    owner = (access.membership is None and request.studio.user_id == request.user.pk
             and request.user.is_authenticated and request.user.can_login)
    totals = GalleryPhoto.objects.for_photographer(request.studio).filter(gallery=gallery).aggregate(
        total=Count("pk"), complete=Count("pk", filter=Q(status="completed")),
        failed=Count("pk", filter=Q(status="failed", upload_queue_dismissed=False)))
    return {
        "can_edit": owner or access.allows_action("galleries.update"),
        "progress": totals["complete"] * 100 // totals["total"] if totals["total"] else None,
        "failed": totals["failed"],
        "owner": owner,
    }


def overview(request, gallery, members):
    from apps.galleries.models import GallerySettings
    from apps.galleries.ownership_flags import management_enabled

    hero = hero_context(request, gallery)
    owner = hero["owner"]
    pending = 0
    if owner and getattr(settings, "VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED", False):
        from apps.visual_search.access_requests import PrivateGalleryAccessRequest
        pending = PrivateGalleryAccessRequest.objects.filter(
            invitation__gallery=gallery, invitation__gallery__photographer=request.studio, status="pending").count()
    transfer = owner and management_enabled() and gallery.ownership_relinquishments.filter(
        status="pending", ownership_revision=gallery.ownership_revision, transfer__status="pending").exists()
    return {
        **hero,
        "team": [m["name"] for m in members if m["selected"]],
        "requests": pending,
        "transfer": transfer,
        "expiry": expiry_notice(gallery.expires_at, timezone.now()),
        "downloads": GallerySettings.objects.filter(gallery=gallery).values_list("allow_downloads", flat=True).first(),
    }

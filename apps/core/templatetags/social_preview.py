import logging
import random

from django import template
from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.db import DatabaseError, transaction
from django.templatetags.static import static
from django.urls import reverse

from apps.galleries.sharing_policy import preference, public_preview
from apps.social_previews.links import absolute, artwork_url, gallery_url

logger = logging.getLogger(__name__)
register = template.Library()


def _approved_path(public_id):
    if not getattr(settings, "SOCIAL_PREVIEWS_ENABLED", False):
        return ""
    from apps.social_previews.service import preview_path
    try:
        # A broken optional receipt query must not poison an outer transaction.
        if transaction.get_connection().in_atomic_block:
            with transaction.atomic():
                return preview_path(public_id)
        return preview_path(public_id)
    except (DatabaseError, SuspiciousFileOperation):
        logger.exception("Gallery preview unavailable for %s", public_id)
        return ""


HOMEPAGE_IMAGES = (
    "hero-ai-photography-platform-mobile",
    "hero-client-photo-discovery-mobile",
    "hero-photographer-marketplace-mobile",
    "hero-photographer-workspace-mobile",
)


@register.simple_tag(takes_context=True)
def social_preview(context, gallery=None):
    """Expose only the selected cover, never gallery photos or invitation tokens."""
    request = context.get("request") or getattr(context, "request", None)
    if request is None:
        # Django's default 500 handler renders without request context.
        return {
            "title": "LumisPixel — Create. Deliver. Grow.",
            "description": "Galleries, clients, bookings—one workspace.",
            "image": "",
            "image_alt": "LumisPixel photography platform",
            "url": "",
        }
    image_name = HOMEPAGE_IMAGES[0]
    if gallery is None and request.path == reverse("core:index"):
        variant = request.GET.get("preview", "")
        image_name = HOMEPAGE_IMAGES[int(variant) - 1] if variant in ("1", "2", "3", "4") else random.choice(HOMEPAGE_IMAGES)
    try:
        image = static(f"img/social/{image_name}-share-v1.jpg")
    except ValueError:
        # A missing manifest entry must not take down an otherwise valid page.
        image = ""
    if gallery is not None:
        visible = public_preview(gallery)
        title = gallery.name if visible and preference(gallery, "show_title") else "LumisPixel Gallery"
        path = _approved_path(gallery.public_id) if visible and preference(gallery, "show_cover") else ""
        return {
            "title": title,
            "description": "",
            "gallery_card": True,
            "rendition": bool(path),
            "image": absolute(request, path) if path else artwork_url(request, image),
            "image_alt": f"Cover of {title}" if path else "LumisPixel photography platform",
            "url": gallery_url(request, gallery.public_id),
        }

    url = request.build_absolute_uri(request.path)
    title = "LumisPixel — Create. Deliver. Grow."
    description = "Galleries, clients, bookings—one workspace."
    image_alt = "LumisPixel photography platform"
    if request.path == reverse("core:index") and request.GET.get("preview") in ("1", "2", "3", "4"):
        url += "?preview=" + request.GET["preview"]
    return {
        "title": title,
        "description": description,
        "image": request.build_absolute_uri(image) if image else "",
        "image_alt": image_alt,
        "url": url,
    }

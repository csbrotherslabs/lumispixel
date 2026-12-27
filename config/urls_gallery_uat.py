"""Loopback-only signed display variants for the isolated UAT server."""
import time
from secrets import compare_digest

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import FileResponse, Http404
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.galleries.derivatives import derivative_name
from apps.galleries.media_delivery import _media_path, sign_media_path
from apps.galleries.storage import gallery_photo_storage
from .gallery_uat import LOOPBACK
from .urls import urlpatterns as application_urls


@never_cache
@require_safe
def display_variant(request, name):
    if (getattr(settings, "GALLERY_UAT_ISOLATED", False) is not True or not settings.DEBUG
            or settings.GALLERY_STORAGE_BACKEND != "local" or settings.GALLERY_STORAGE_ENVIRONMENT != "dev"
            or request.META.get("REMOTE_ADDR") not in LOOPBACK):
        raise Http404
    query = request.GET
    if any(len(query.getlist(k)) != 1 for k in ("expires", "signature", "variant")):
        raise Http404
    variant = query["variant"]
    if variant not in ("thumbnail", "preview", "card"):
        raise Http404
    try:
        expires = int(query["expires"])
        if not time.time() < expires <= time.time() + 3600:
            raise Http404
        expected = sign_media_path(_media_path(name), expires, variant)
        if not compare_digest(expected, query["signature"]):
            raise Http404
        stream = gallery_photo_storage().open(derivative_name(name, variant), "rb")
    except (ValueError, TypeError, FileNotFoundError, SuspiciousFileOperation):
        raise Http404 from None
    return FileResponse(stream, content_type="image/webp")


urlpatterns = [
    path("_gallery-uat/private/dev/<path:name>", display_variant),
    *application_urls,
]

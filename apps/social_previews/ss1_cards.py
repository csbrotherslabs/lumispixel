"""Development workspace only. The public SS1 gateway never mounts this view."""
from io import BytesIO
import os
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponseRedirect
from PIL import Image, ImageOps

from .ss1_stage import SITE_BUCKET, SITE_TITLE


def site_workspace():
    return (
        os.environ.get("SS1_SITE_FIXTURE") == "1" and settings.DEBUG
        and settings.GALLERY_STORAGE_BACKEND == "local"
        and settings.GALLERY_STORAGE_ENVIRONMENT == "dev"
        and settings.USER_UPLOAD_STORAGE_BACKEND == "b2"
        and settings.B2_SITE_BUCKET_NAME == SITE_BUCKET
    )


def delivery_origin():
    """Only the configured developer's loopback service or the dev media host."""
    base = settings.MEDIA_DELIVERY_BASE_URL.rstrip("/")
    if base in {"https://media-dev.lumispixel.com", "http://127.0.0.1:8787"}:
        return base
    return ""


def card_redirect(url, variant):
    origin = delivery_origin()
    if not origin or not url or not url.startswith(origin + "/private/dev/galleries/"):
        raise Http404
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    if (parts.fragment or query.get("variant") != [variant] or not query.get("signature")
            or not query.get("expires")):
        raise Http404
    return HttpResponseRedirect(url)


def workspace_card(gallery, photo=None):
    """Only called after the existing workspace gallery and photo scope checks."""
    if not site_workspace():
        raise Http404
    signed = delivery_origin() and settings.MEDIA_SIGNING_SECRET
    if gallery.cover_image and (gallery.name == SITE_TITLE or not signed or delivery_origin() == "http://127.0.0.1:8787"):
        # Existing uploads are stored separately from gallery originals. A private
        # thumbnail can be rendered here even when the media worker is unavailable.
        if not gallery.cover_image.name.startswith("galleries/covers/"):
            raise Http404
        with gallery.cover_image.open("rb") as source, Image.open(source) as image:
            if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                raise Http404
            image.draft("RGB", (1920, 1920))
            image.thumbnail((960, 960), Image.Resampling.LANCZOS)
            frame = ImageOps.exif_transpose(image).convert("RGB")
        data = BytesIO()
        frame.save(data, "WEBP", quality=80)
        data.seek(0)
        response = FileResponse(data, content_type="image/webp")
    else:
        # Existing derivatives are on the signed development media service.
        if not signed:
            raise Http404("SS1 card needs the development media origin and signing key.")
        url = gallery.cover_mobile_url if gallery.cover_image else photo.card_thumbnail_url
        response = card_redirect(url, "thumbnail" if gallery.cover_image else "card")
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Content-Type-Options"] = "nosniff"
    return response

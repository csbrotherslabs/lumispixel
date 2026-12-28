"""Development workspace only. The public SS1 gateway never mounts this view."""
from io import BytesIO
import os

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


def workspace_card(gallery, photo=None):
    """Only called after the existing workspace gallery and photo scope checks."""
    if not site_workspace():
        raise Http404
    if gallery.name == SITE_TITLE and gallery.cover_image:
        # This session has no derivative worker. Render the uploaded fixture only.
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
        if (settings.MEDIA_DELIVERY_BASE_URL != "https://media-dev.lumispixel.com"
                or not settings.MEDIA_SIGNING_SECRET):
            raise Http404
        url = gallery.cover_mobile_url if gallery.cover_image else photo.card_thumbnail_url
        if not url or not url.startswith(settings.MEDIA_DELIVERY_BASE_URL + "/private/dev/"):
            raise Http404
        response = HttpResponseRedirect(url)
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Content-Type-Options"] = "nosniff"
    return response

"""Bounded JPEG exports. Never fall back to source bytes."""
from io import BytesIO

from django.core.exceptions import PermissionDenied
from django.http import Http404

from .sharing_policy import photo_share_allowed
from apps.social_previews.watermarks import SocialMark, apply_mark, social_mark
from PIL import Image, ImageDraw, ImageFont, ImageOps

DOWNLOAD_EDGES = {"small": 1280, "medium": 2048, "large": 3840}


def _stamp(image, label, density):
    draw = ImageDraw.Draw(image, "RGBA")
    width, height = image.size
    size = max(8, min(width, height) // 22)
    font = ImageFont.load_default(size=size)
    if draw.textlength(label, font=font) > width * .9:
        size = max(6, int(size * width * .9 / draw.textlength(label, font=font)))
        font = ImageFont.load_default(size=size)
    columns = min(density, max(1, int(width / (draw.textlength(label, font=font) + size))))
    for row in range(density):
        for col in range(columns):
            point = ((col + .5) * width / columns, (row + .5) * height / density)
            draw.text(point, label, font=font, anchor="mm", fill=(255, 255, 255, 185),
                      stroke_width=max(1, size // 24), stroke_fill=(0, 0, 0, 130))


def resized_download(photo, size, *, mark=None):
    edge = DOWNLOAD_EDGES[size]
    with photo.open_owned_file("rb") as source:
        try:
            with Image.open(source) as opened:
                opened.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                image = ImageOps.exif_transpose(opened).convert("RGB")
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise Http404("Image unavailable") from exc
    image.info.clear()
    if isinstance(mark, SocialMark):
        apply_mark(image, mark)
    elif mark:
        _stamp(image, *mark)
    output = BytesIO()
    image.save(output, format="JPEG", quality=90)
    output.seek(0)
    return output


def sharing_copy(photo, gallery, permissions, *, remaining_downloads):
    """Render only an already authorized, tenant-scoped photo. No source-file option."""
    if (photo.gallery_id != gallery.pk or photo.photographer_id != gallery.photographer_id
            or not photo.is_visible or photo.status != photo.Status.COMPLETED
            or not photo_share_allowed(gallery, permissions, remaining_downloads=remaining_downloads)):
        raise PermissionDenied
    return resized_download(photo, "medium", mark=social_mark(gallery, permissions))

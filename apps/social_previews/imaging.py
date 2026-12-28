"""Render social JPEGs in background workers only."""
from io import BytesIO

from PIL import Image, ImageOps

from apps.galleries.photo_downloads import _stamp
from .watermarks import SocialMark, apply_mark

SIZE = (1200, 630)
LIMIT = 600_000


def render(source, *, x, y, zoom, fit, mark):
    with Image.open(source) as original:
        if original.width * original.height > Image.MAX_IMAGE_PIXELS:
            raise ValueError("Social cover exceeds the decode limit")
        original.draft("RGB", (3600, 3600))
        image = ImageOps.exif_transpose(original).convert("RGB")
    position = tuple(max(0, min(1, value / 100)) for value in (x, y))
    if fit == "contain":
        frame = ImageOps.pad(image, SIZE, Image.Resampling.LANCZOS, color="#181818", centering=position)
    else:
        factor = max(1, min(3, zoom / 100))
        scale = min(image.width / SIZE[0], image.height / SIZE[1]) / factor
        w, h = (v * scale for v in SIZE)
        left = (image.width - w) * position[0]
        top = (image.height - h) * position[1]
        frame = image.resize(SIZE, Image.Resampling.LANCZOS, box=(left, top, min(image.width, left + w),
                                                                  min(image.height, top + h)))
    frame.info.clear()
    if isinstance(mark, SocialMark):
        apply_mark(frame, mark)
    elif mark:
        _stamp(frame, *mark)
    for quality in (88, 80, 72, 60, 48, 34, 20):
        out = BytesIO()
        frame.save(out, "JPEG", optimize=True, quality=quality, subsampling=2)
        if out.tell() < LIMIT:
            return out.getvalue()
    raise ValueError("Cannot meet social JPEG budget")

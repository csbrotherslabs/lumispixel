"""Social-only mark selection. Never alter ordinary downloads or purchased files."""
from io import BytesIO
import logging
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont, ImageOps

from apps.galleries.sharing_policy import export_mark

logger = logging.getLogger(__name__)

STYLES = (("inherit", "Use gallery settings"), ("none", "No watermark"),
          ("text", "Single text"), ("logo", "Studio logo"), ("repeat", "Repeated text"))
POSITIONS = (("bl", "Bottom left"), ("br", "Bottom right"), ("center", "Center"),
             ("tl", "Top left"), ("tr", "Top right"))
SIZES = (("small", "Small"), ("medium", "Medium"), ("large", "Large"))
DEFAULTS = dict(style="inherit", position="bl", size="medium", opacity=75)


class SocialMark(NamedTuple):
    label: str
    density: int
    style: str
    position: str
    size: str
    opacity: int
    logo: str


def options(prefs):
    return {**DEFAULTS, **(getattr(prefs, "social_watermark", None) or {})}


def logo_name(studio):
    return getattr(getattr(studio, "business_logo", None), "name", "") or ""


def update_options(data, prefs, gallery, policy):
    fields = ["social_" + key for key in DEFAULTS]
    if not any(key in data for key in fields):
        return  # Older forms leave the saved social settings untouched.
    if any(len(data.getlist(key)) != 1 for key in fields):
        raise ValueError("Incomplete or duplicate social watermark settings.")
    values = {key: data["social_" + key] for key in DEFAULTS}
    for key, choices in (("style", STYLES), ("position", POSITIONS), ("size", SIZES)):
        if values[key] not in dict(choices):
            raise ValueError("Invalid social watermark option.")
    if values["opacity"] not in {str(n) for n in range(25, 101)}:
        raise ValueError("Choose a watermark opacity between 25 and 100 percent.")
    values["opacity"] = int(values["opacity"])
    if values["style"] == "none" and policy.watermark != "none":
        raise ValueError("Gallery protection requires a watermark.")
    if policy.watermark == "all" and values["style"] != "inherit":
        raise ValueError("All images requires the gallery watermark.")
    if values["style"] == "logo" and not logo_name(gallery.photographer):
        raise ValueError("Add a studio logo to your profile first.")
    prefs.social_watermark = values


def studio_label(studio):
    return (studio.business_name or studio.display_name or "").strip() or "LumisPixel"


def social_mark(gallery, policy, *, preview=False):
    baseline = export_mark(gallery, policy, preview=preview)
    values = options(getattr(gallery, "sharing_preferences", None))
    style = values["style"]
    if policy.watermark not in ("none", "preview") or style in ("inherit", "none"):
        return baseline
    studio = gallery.photographer
    label = studio_label(studio)
    logo = logo_name(studio) if style == "logo" else ""
    density = max(1, min(5, policy.watermark_density)) if style == "repeat" else 1
    return SocialMark(" ".join(label.split())[:100], density, style, values["position"], values["size"],
                      values["opacity"], logo)


def _logo(name, bounds):
    # Only the profile's ImageField storage and saved key. No URL or POST file input.
    from apps.accounts.models import PhotographerProfile

    storage = PhotographerProfile._meta.get_field("business_logo").storage
    limit = 4 * 1024 * 1024
    try:
        with storage.open(name, "rb") as handle:
            data = handle.read(limit + 1)
    except Exception:
        # Remote storage adapters can raise provider-specific exceptions.
        logger.warning("Social logo unavailable, using studio text")
        return None
    try:
        if len(data) > limit:
            return None
        with Image.open(BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as source:
            if source.width * source.height > 8_000_000:
                return None
            rgba = ImageOps.exif_transpose(source).convert("RGBA")
            visible = rgba.getbbox()
            if not visible:
                return None
            logo = ImageOps.contain(rgba.crop(visible), bounds)
            alpha = logo.getchannel("A")
            if min(logo.size) < 3 or sum(alpha.histogram()[128:]) < logo.width * logo.height * .01:
                return None
            return logo
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def mark_layer(size, mark, *, fallback=True):
    width, height = size
    scale = {"small": .75, "medium": 1, "large": 1.4}[mark.size]
    edge = min(width, height)
    bounds = (max(1, round(width * .22 * scale)), max(1, round(edge * .13 * scale)))
    layer = _logo(mark.logo, bounds) if mark.logo else None
    if layer is None and fallback:
        font = ImageFont.load_default(size=max(8, round(edge * .044 * scale)))
        stroke = max(1, edge // 500)
        box = font.getbbox(mark.label, stroke_width=stroke)
        layer = Image.new("RGBA", (max(1, box[2]-box[0]), max(1, box[3]-box[1])))
        ImageDraw.Draw(layer).text((-box[0], -box[1]), mark.label, fill="white", font=font,
                                   stroke_width=stroke, stroke_fill="black")
    return layer


def apply_mark(image, mark):
    width, height = image.size
    edge = min(width, height)
    layer = mark_layer(image.size, mark)
    if mark.style == "repeat":
        rows = mark.density
        cols = min(rows, max(1, width // (layer.width + 12)))
    else:
        rows = cols = 1
    layer.thumbnail((max(1, int(width * .93 / cols)), max(1, int(height * .93 / rows))),
                    Image.Resampling.LANCZOS)
    layer.putalpha(layer.getchannel("A").point(lambda v: v * mark.opacity / 100))
    dx, dy = width - layer.width, height - layer.height
    margin = min(round(edge * .035), dx // 2, dy // 2)
    if mark.style != "repeat" and mark.position != "center":
        x = margin if mark.position.endswith("l") else dx - margin
        y = margin if mark.position.startswith("t") else dy - margin
        image.paste(layer, (x, y), layer)
        return
    for row in range(rows):
        for col in range(cols):
            x = round((col + .5) * width / cols - layer.width / 2)
            y = round((row + .5) * height / rows - layer.height / 2)
            image.paste(layer, (x, y), layer)

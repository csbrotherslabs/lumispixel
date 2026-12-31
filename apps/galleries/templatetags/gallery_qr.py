import base64
import io
from hashlib import sha256

import qrcode
from django import template
from django.utils.safestring import mark_safe
from qrcode.image.svg import SvgPathImage

register = template.Library()


def _qr_code(value):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(value)
    qr.make(fit=True)
    return qr


def qr_png_data_uri(value):
    if not value:
        return ""
    buffer = io.BytesIO()
    _qr_code(value).make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def qr_svg_data_uri(value):
    if not value:
        return ""
    buffer = io.BytesIO()
    _qr_code(value).make_image(image_factory=SvgPathImage).save(buffer)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


@register.simple_tag
def gallery_qr_png(value):
    return mark_safe(qr_png_data_uri(value))


@register.simple_tag
def gallery_qr_svg(value):
    return mark_safe(qr_svg_data_uri(value))


@register.simple_tag
def gallery_layout_key(gallery, preview=False):
    """Keep raw gallery identifiers and links out of the layout controls."""
    identifier = getattr(gallery, "public_id", None)
    if not identifier:
        return ""
    scope = "preview" if preview else "viewer"
    return sha256(f"lp-glass:{scope}:{identifier}".encode()).hexdigest()[:32]


@register.filter
def studio_initials(name):
    return "".join(word[0] for word in str(name).split()[:2]).upper()


@register.simple_tag
def gallery_portrait(photographer):
    """Only reuse an eligible published portrait, never a replacement draft."""
    photo = getattr(photographer, "profile_photo", None)
    if not photo:
        return ""
    from apps.photographers.publishing import PUBLISHED_KEY, THEME_DEFINITIONS, publication_account_allowed

    website = getattr(photographer, "website_profile", None)
    content = getattr(website, "theme_content", None)
    published = content.get(PUBLISHED_KEY) if isinstance(content, dict) else None
    if (isinstance(published, dict)
            and isinstance(published.get("theme"), str)
            and published["theme"] in THEME_DEFINITIONS
            and published.get("portrait") == photo.name
            and publication_account_allowed(photographer.user)):
        return photo.url
    return ""

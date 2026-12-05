"""Select installed dimensional marketing artwork, with existing image fallbacks.

The same six assets serve mobile heroes and product cards. Before adding the
generated asset bundle, every route remains usable with repository-owned images.
"""
from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.templatetags.static import static

register = template.Library()

FALLBACKS = {
    "photographer-workspace": "img/landing/gallery/workflow-business-dashboard.webp",
    "client-galleries": "img/landing/gallery/workflow-client-gallery.webp",
    "ai-photo-tools": "img/landing/gallery/workflow-ai-editing.webp",
    "photographer-websites": "img/photographers/theme-previews/frame/frame-hero-wedding.webp",
    "client-experience": "img/landing/gallery/hero-client-photo-discovery.webp",
    "marketplace": "img/landing/gallery/hero-photographer-marketplace.webp",
}


def artwork_path(slug):
    fallback = FALLBACKS[slug]
    preferred = f"img/marketing/products/{slug}.webp"
    # Manifest storage must only reference assets collected into its manifest.
    # Development and StaticLiveServerTestCase can resolve source assets directly.
    manifest = getattr(staticfiles_storage, "hashed_files", None)
    if manifest is not None and not settings.DEBUG:
        return preferred if preferred in manifest else fallback
    return preferred if finders.find(preferred) else fallback


@register.simple_tag
def marketing_artwork(slug):
    return static(artwork_path(slug))

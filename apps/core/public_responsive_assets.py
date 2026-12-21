"""Explicit public-only responsive asset registry. Never touches uploaded photos."""
from pathlib import Path
from functools import lru_cache
import json
from django.conf import settings

MANIFEST = "img/public-responsive/manifest.json"
TARGETS = {
    "img/landing/gallery/hero-ai-photography-platform.webp": ((768,1200), 84),
    "img/landing/gallery/hero-ai-photography-platform-mobile.webp": ((480,768,960,1080), 84),
    "img/landing/gallery/hero-client-photo-discovery.webp": ((768,1200), 84),
    "img/landing/gallery/hero-client-photo-discovery-mobile.webp": ((480,768,960,1080), 84),
    "img/landing/gallery/hero-photographer-workspace.webp": ((768,1200), 84),
    "img/landing/gallery/hero-photographer-workspace-mobile.webp": ((480,768,960,1080), 84),
    "img/landing/gallery/hero-photographer-marketplace.webp": ((768,1200), 84),
    "img/landing/gallery/hero-photographer-marketplace-mobile.webp": ((480,768,960,1080), 84),
    "img/photographers/gallery/lumispixel-gallery-standard-filterable-preview.webp": ((240,320,400,480,560,640,800,960), 86),
    "img/photographers/gallery/lumispixel-gallery-story-preview.webp": ((240,320,400,480,560,640,800,960), 86),
    "img/photographers/gallery/lumispixel-gallery-masonry-preview.webp": ((240,320,400,480,560,640,800,960), 86),
    "img/photographers/gallery/lumispixel-gallery-cinematic-preview.webp": ((240,320,400,480,560,640,800,960), 86),
    "img/landing/gallery/destination-canyon-sunset.webp": ((320,480,560,640,720,744,768,840,960,1200), 74),
    "img/landing/gallery/audience-hire-photographer.webp": ((320,480,560,640,720,768,960,1200), 84),
    "img/landing/gallery/marketplace-sample-portraits.webp": ((320,480,560,640,720,768,960,1200), 84),
    "img/landing/gallery/photo-match-event-result-01.webp": ((320,640,960), 84),
    "img/landing/gallery/photo-match-event-result-02.webp": ((320,640,960), 84),
    "img/landing/gallery/photo-match-event-result-03.webp": ((320,640,960), 84),
    # Below-the-fold homepage demo assets (public, static originals only).
    "img/landing/gallery/culling_01.webp": ((240,320,480,640,960,1200), 84),
    "img/landing/gallery/culling_02.webp": ((240,320,480,640,960,1200), 84),
    "img/landing/gallery/culling_03.webp": ((240,320,480,640,960,1200), 84),
    "img/landing/gallery/culling_04.webp": ((240,320,480,640,960,1200), 84),
    "img/landing/gallery/culling_05.webp": ((240,320,480,640,960,1200), 84),
    "img/landing/gallery/culling_07.webp": ((240,320,480,640,960,1200), 84),
    "img/landing/gallery/edit_after.webp": ((480,768,960,1200,1440), 84),
    "img/landing/gallery/edit_before.webp": ((480,768,960,1200,1440), 84),
    "img/landing/gallery/professional-portrait-collection.webp": ((480,768,960,1200,1440), 84),
    "img/landing/gallery/selfie.webp": ((64,116,174,240), 84),
    "img/photographers/gallery/bridal-bouquet-closeup.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/bride-closeup-veil-portrait.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/wedding-cake-dessert-table.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/wedding-church-ceremony-aisle.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/wedding-couple-ballroom-first-dance.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/wedding-couple-beach-sunset-walk.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/wedding-couple-black-and-white-portrait.webp": ((480,768,960,1200,1440), 84),
    "img/photographers/gallery/wedding-couple-lakeside-ceremony-kiss.webp": ((240,320,480,640,768,960,1200,1440), 84),
    "img/photographers/gallery/wedding-couple-lakeside-vows.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/wedding-couple-sparkler-exit.webp": ((480,768,960,1200,1440), 84),
    "img/photographers/gallery/wedding-couple-sunset-portrait.webp": ((240,320,480,640,960,1200), 84),
    "img/photographers/gallery/wedding-invitation-rings-flatlay.webp": ((480,768,960,1200,1440), 84),
    "img/photographers/gallery/wedding-lakeside-reception-tablescape.webp": ((480,768,960,1200,1440), 84),
    "img/photographers/gallery/wedding-rings-floral-detail.webp": ((240,320,480,640,768,960,1200,1440), 84),
    "img/photographers/gallery/wedding-sunset-lake-overlook.webp": ((240,320,480,640,768,960,1200,1440), 84),
    "img/lumis_logo_v1.png": ((180,360,540), None),
    "img/lumis_favicon_v1.png": ((32,180), None),
}


FAVICON_SOURCE = "img/lumis_favicon_v1.png"
# Only these four public portraits may use a recompressed native-width
# derivative. Never re-encode an uploaded photograph or replace an original.
FULL_WIDTH_SOURCES = frozenset({
    "img/landing/gallery/hero-ai-photography-platform-mobile.webp",
    "img/landing/gallery/hero-client-photo-discovery-mobile.webp",
    "img/landing/gallery/hero-photographer-workspace-mobile.webp",
    "img/landing/gallery/hero-photographer-marketplace-mobile.webp",
})


def allowed_width(source, width, original_width):
    return 0 < width < original_width or (width == original_width and source in FULL_WIDTH_SOURCES)


def variant_format(source):
    return "PNG" if source == FAVICON_SOURCE else "WEBP"


def variant_name(source, width):
    # Separate generated directory, keeping the original path identity.
    extension = variant_format(source).lower()
    return "img/public-responsive/" + str(Path(source).with_suffix("")).replace("\\", "/").removeprefix("img/") + f"-{width}w.{extension}"


@lru_cache(maxsize=8)
def _read_manifest(path, modified, size):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return value.get("assets", {}) if value.get("version") == 1 else {}
    except (OSError, ValueError, AttributeError):
        return {}


def responsive_manifest():
    path = Path(settings.BASE_DIR) / "static" / MANIFEST
    try:
        stat = path.stat()
    except OSError:
        return {}
    return _read_manifest(str(path), stat.st_mtime_ns, stat.st_size)

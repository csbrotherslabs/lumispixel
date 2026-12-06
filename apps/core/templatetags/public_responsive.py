"""Render responsive candidates only when the build has generated them."""
from pathlib import Path

from django import template
from django.conf import settings
from django.templatetags.static import static

from apps.core.public_responsive_assets import (FAVICON_SOURCE, TARGETS, allowed_width,
                                                 responsive_manifest, variant_name)

register = template.Library()


def request_manifest(context):
    request = context.get("request")
    manifest = getattr(request, "_lpp_responsive_manifest", None)
    if manifest is None:
        manifest = responsive_manifest()
        if request is not None:
            request._lpp_responsive_manifest = manifest
    return manifest


def candidate_url(source, variant):
    name = variant_name(source, variant["width"])
    if name != variant["path"]:
        return ""
    if settings.DEBUG and not (Path(settings.BASE_DIR) / "static" / name).is_file():
        return ""
    return static(name)


@register.simple_tag(takes_context=True)
def public_srcset(context, source):
    if source not in TARGETS or source == FAVICON_SOURCE:
        return ""
    entry = request_manifest(context).get(source)
    if not entry:
        return ""
    candidates = []
    try:
        for variant in entry["variants"]:
            width = variant["width"]
            if width not in TARGETS[source][0] or not allowed_width(source, width, entry["width"]):
                continue
            url = candidate_url(source, variant)
            if url:
                candidates.append((width, url))
        if not candidates:
            return ""
        # A smaller native-width derivative supersedes the original in
        # srcset. The untouched original remains the HTML src/fallback.
        if not any(width == entry["width"] for width, _ in candidates):
            candidates.append((entry["width"], static(source)))
        return ", ".join(f"{url} {width}w" for width, url in sorted(candidates))
    except (ValueError, KeyError, TypeError):
        # A missing collected asset must not break public page rendering.
        return ""



@register.simple_tag(takes_context=True)
def public_favicon(context, width):
    """Return an exact-size PNG derivative, or the untouched original."""
    entry = request_manifest(context).get(FAVICON_SOURCE, {})
    try:
        if width in TARGETS[FAVICON_SOURCE][0]:
            for variant in entry.get("variants", []):
                if variant["width"] == width and allowed_width(FAVICON_SOURCE, width, entry["width"]):
                    url = candidate_url(FAVICON_SOURCE, variant)
                    if url:
                        return url
    except (ValueError, KeyError, TypeError):
        pass
    return ""

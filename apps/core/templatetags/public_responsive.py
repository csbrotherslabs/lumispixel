"""Render responsive candidates only when the build has generated them."""
from pathlib import Path

from django import template
from django.conf import settings
from django.templatetags.static import static

from apps.core.public_responsive_assets import TARGETS, responsive_manifest, variant_name

register = template.Library()


@register.simple_tag(takes_context=True)
def public_srcset(context, source):
    if source not in TARGETS:
        return ""
    request = context.get("request")
    manifest = getattr(request, "_lpp_responsive_manifest", None)
    if manifest is None:
        manifest = responsive_manifest()
        if request is not None:
            request._lpp_responsive_manifest = manifest
    entry = manifest.get(source)
    if not entry:
        return ""
    candidates = []
    try:
        for variant in entry["variants"]:
            width = variant["width"]
            if width not in TARGETS[source][0] or width >= entry["width"]:
                continue
            name = variant_name(source, width)
            if name != variant["path"]:
                continue
            if settings.DEBUG and not (Path(settings.BASE_DIR) / "static" / name).is_file():
                continue
            candidates.append((width, static(name)))
        if not candidates:
            return ""
        candidates.append((entry["width"], static(source)))
        return ", ".join(f"{url} {width}w" for width, url in sorted(candidates))
    except (ValueError, KeyError, TypeError):
        # A missing collected asset must not break public page rendering.
        return ""

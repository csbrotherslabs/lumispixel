from copy import deepcopy
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.core.views import add, public_page as core_public_page
from .themes import DEMO_CONTENT, SECTION_LIBRARY, resolved_section_keys, theme_by_slug, theme_options
from .templatetags.theme_preview_media import THEME_PREVIEW_MEDIA

add("photographer_websites", "Photographer Websites", "Products", description="Introduce portfolio-ready photographer websites connected to the LumisPixel platform.")


def public_page(request, page_key):
    if page_key == "photographer_websites":
        themes = theme_options()
        for theme in themes:
            theme["marketing_image"] = THEME_PREVIEW_MEDIA[theme["slug"]]["hero"][0]
        return render(request, "photographer_websites.html", {"themes": themes})
    return core_public_page(request, page_key)


@require_GET
def public_theme_demo(request, theme_slug):
    """Static sample only; never load or create a photographer's website."""
    theme = theme_by_slug(theme_slug)
    if not theme or theme["slug"] != theme_slug:
        raise Http404("Unknown website theme")
    sections = [dict(key=key, **SECTION_LIBRARY[key])
                for key in resolved_section_keys(theme["value"])]
    return render(request, theme["preview_template"], {
        "theme": theme, "sections": sections, "demo": deepcopy(DEMO_CONTENT),
        "marketing_demo": True,
    })

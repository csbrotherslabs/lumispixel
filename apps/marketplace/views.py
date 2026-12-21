from django.shortcuts import render

from apps.core.views import add, public_page as core_public_page

add("find_photographer", "Find a Photographer", "Products", description="Connect clients with photographers through a future LumisPixel discovery marketplace.")
add("marketplace", "Marketplace", "Business Hub", description="Promote photographer discovery, booking interest, and marketplace growth opportunities.")


def public_page(request, page_key):
    if page_key in {"find_photographer", "marketplace"}:
        return render(request, "marketplace/find_photographer.html")
    return core_public_page(request, page_key)

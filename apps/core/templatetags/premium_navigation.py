"""Select the public marketing navbar by resolved route, never by URL prefix."""
from django import template

register = template.Library()

PRODUCT_ROUTES = frozenset({
    "core:products", "core:for_photographers", "galleries:client_galleries",
    "ai_engine:photo_search", "ai_engine:editing_culling", "photographers:websites",
    "clients:for_clients", "marketplace:find_photographer", "marketplace:marketplace",
    "accounts:find-photos-placeholder",
})
COMPANY_ROUTES = frozenset({
    "core:company", "core:about", "core:our_story", "core:careers",
    "core:partners", "core:contact", "core:privacy_policy",
    "core:terms_of_service", "core:cookie_policy", "core:accessibility",
})
RESOURCE_ROUTES = frozenset({
    "core:resources", "core:how_it_works", "core:documentation", "core:help_center",
    "core:faq", "core:release_notes", "core:system_status", "core:tutorials",
    "core:community", "core:blog", "support_help_center",
})


@register.simple_tag
def premium_navigation(request):
    match = getattr(request, "resolver_match", None)
    route = getattr(match, "view_name", "")
    group = ""
    if route == "core:index":
        group = "home"
    elif route in PRODUCT_ROUTES:
        group = "products"
    elif route == "core:solutions" or route.startswith("core:solution_"):
        group = "solutions"
    elif route == "core:business_hub" or route.startswith("core:business_hub_"):
        group = "business"
    elif route == "core:pricing":
        group = "pricing"
    elif route in RESOURCE_ROUTES or route.startswith("core:resources_"):
        group = "resources"
    elif route in COMPANY_ROUTES:
        group = "company"
    return {"enabled": bool(group), "group": group, "route": route}

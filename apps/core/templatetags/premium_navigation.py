"""Select the shared public shell by resolved route, never by user role."""
from django import template

register = template.Library()

PRODUCT_ROUTES = frozenset({
    "core:products", "core:for_photographers", "galleries:client_galleries", "core:gallery_demo",
    "ai_engine:photo_search", "ai_engine:editing_culling", "photographers:websites",
    "clients:for_clients", "marketplace:find_photographer", "marketplace:marketplace",
    "accounts:find-photos-placeholder", "accounts:marketplace-request-placeholder",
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


# Shared public account-entry pages, not private account settings or workspaces.
ACCOUNT_ENTRY_ROUTES = frozenset({
    "accounts:get-started", "accounts:login", "accounts:client-signup",
    "accounts:photographer-signup", "accounts:password-reset",
    "accounts:password-reset-done", "accounts:password-reset-confirm",
    "accounts:password-reset-complete", "accounts:verification-pending",
    "accounts:verify-email", "accounts:email-verification-required",
    "accounts:password-reset-required",
})

# Account pages with self-contained CSS; legacy form styling is migrated separately.
LEAN_ACCOUNT_CSS_ROUTES = frozenset({
    "accounts:get-started", "accounts:password-reset",
    "accounts:password-reset-done", "accounts:password-reset-confirm",
    "accounts:password-reset-complete",
})
PASSWORD_CONTROL_ROUTES = frozenset({
    "accounts:login", "accounts:client-signup",
    "accounts:photographer-signup", "accounts:password-reset-confirm",
})


@register.simple_tag
def premium_navigation(request):
    match = getattr(request, "resolver_match", None)
    route = getattr(match, "view_name", "") or ""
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
    lean_assets = route in LEAN_ACCOUNT_CSS_ROUTES or route in {"core:index", "core:pricing", "core:gallery_demo", "core:products", "core:for_photographers", "galleries:client_galleries", "ai_engine:photo_search", "ai_engine:editing_culling",
                            "photographers:websites", "clients:for_clients", "marketplace:find_photographer",
                            "marketplace:marketplace", "accounts:find-photos-placeholder"}
    return {"enabled": bool(group) or route in ACCOUNT_ENTRY_ROUTES,
            "group": group, "route": route, "lean_assets": lean_assets,
            "lean_scripts": lean_assets or route in ACCOUNT_ENTRY_ROUTES,
            "password_control": route in PASSWORD_CONTROL_ROUTES}

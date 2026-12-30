"""Select account chrome by page, never by login alone."""
from django import template

register = template.Library()

CLIENT_PAGES = {
    "clients:dashboard", "clients:gallery-library", "clients:setup-dashboard",
    "clients:client_setup_dashboard", "clients:onboarding-welcome",
    "clients:onboarding-profile", "clients:onboarding-how-it-works",
    "galleries:ownership_review", "visual_search:selfie-privacy",
}


@register.simple_tag(takes_context=True)
def use_client_footer(context):
    request = context.get("request")
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    page = getattr(getattr(request, "resolver_match", None), "view_name", None)
    if page in CLIENT_PAGES:
        return True
    if page in {"accounts:account-settings", "notifications:index"}:
        return user.last_active_workspace == "client" and (user.is_client or user.has_client_profile)
    return False

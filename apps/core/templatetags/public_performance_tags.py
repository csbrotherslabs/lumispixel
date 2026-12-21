from django import template
from django.conf import settings
from apps.core.public_performance import PUBLIC_ROUTES

register = template.Library()


@register.simple_tag
def public_browser_diagnostics(request):
    return bool(
        settings.DEBUG and settings.PUBLIC_PERFORMANCE_BROWSER_DEBUG
        and getattr(getattr(request, "resolver_match", None), "view_name", None) in PUBLIC_ROUTES
    )

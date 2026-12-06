"""Keep application responses outside the static CDN cache boundary."""
from django.conf import settings
from django.utils.cache import add_never_cache_headers


class DynamicCacheBoundaryMiddleware:
    """WhiteNoise runs first; only application responses reach this layer."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # Dynamic HTML, API, redirects and missing static paths must not be
        # cached at Cloudflare. The separate gallery Worker is unaffected.
        response["Cloudflare-CDN-Cache-Control"] = "no-store"
        match = getattr(request, "resolver_match", None)
        account_route = match is not None and "accounts" in match.namespaces
        content_type = response.get("Content-Type", "").split(";", 1)[0].lower()
        # A session cookie is a conservative proxy for personalized HTML;
        # avoid forcing lazy authentication/session reads on marketing pages.
        session_html = (
            content_type == "text/html"
            and settings.SESSION_COOKIE_NAME in request.COOKIES
        )
        if account_route or session_html:
            add_never_cache_headers(response)
        return response

"""Opt-in public request diagnostics: fixed route labels, no request data."""
import json
import logging
from time import perf_counter
from django.conf import settings

logger = logging.getLogger("lumispixel.public_performance")
PUBLIC_ROUTES = frozenset({
    "core:index", "core:pricing", "core:products", "core:for_photographers",
    "core:gallery_demo", "galleries:client_galleries", "ai_engine:photo_search",
    "ai_engine:editing_culling", "photographers:websites", "clients:for_clients",
    "marketplace:find_photographer", "accounts:get-started", "accounts:login",
})


class PublicPerformanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        timing = settings.PUBLIC_PERFORMANCE_TIMING
        logging_enabled = settings.PUBLIC_PERFORMANCE_LOGGING
        if not (timing or logging_enabled) or request.method not in ("GET", "HEAD"):
            return self.get_response(request)
        start = perf_counter()
        response = self.get_response(request)
        route = getattr(getattr(request, "resolver_match", None), "view_name", None)
        if route not in PUBLIC_ROUTES or response.streaming:
            return response
        duration = round((perf_counter() - start) * 1000, 2)
        if timing:
            value = f"app;dur={duration:.2f}"
            existing = response.get("Server-Timing")
            response["Server-Timing"] = f"{existing}, {value}" if existing else value
        if logging_enabled:
            logger.info(json.dumps({
                "event": "public_request_timing", "route": route,
                "status": response.status_code, "app_ms": duration,
            }, separators=(",", ":")))
        return response

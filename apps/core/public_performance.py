"""Opt-in public request diagnostics: fixed route labels, no request data."""
import json
import logging
from contextlib import contextmanager
from functools import wraps
from time import perf_counter
from django.conf import settings
from django.db import connection
from django.urls import Resolver404, resolve

logger = logging.getLogger("lumispixel.public_performance")
PUBLIC_ROUTES = frozenset({
    "core:index", "core:pricing", "core:products", "core:for_photographers",
    "core:gallery_demo", "galleries:client_galleries", "ai_engine:photo_search",
    "ai_engine:editing_culling", "photographers:websites", "clients:for_clients",
    "marketplace:find_photographer", "accounts:get-started", "accounts:login",
})
PHASES = frozenset({"authentication", "pricing", "pricing_read", "pricing_format", "page_render", "workspace_navigation", "internal_navigation", "notifications"})


@contextmanager
def public_phase(request, name):
    stats = getattr(request, "_public_db_diagnostics", None)
    if stats is None or name not in PHASES:
        yield
        return
    start = perf_counter()
    count, db_ms = stats["db_queries"], stats["db_ms"]
    try:
        yield
    finally:
        phase = stats["phases"].setdefault(name, {"ms": 0.0, "db_queries": 0, "db_ms": 0.0})
        phase["ms"] += (perf_counter() - start) * 1000
        phase["db_queries"] += stats["db_queries"] - count
        phase["db_ms"] += stats["db_ms"] - db_ms


def measure_public_phase(name):
    def decorate(func):
        @wraps(func)
        def wrapped(request, *args, **kwargs):
            with public_phase(request, name):
                return func(request, *args, **kwargs)
        return wrapped
    return decorate


class PublicPerformanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        # AuthenticationMiddleware has installed the lazy user at this point.
        # Resolve it here only during opt-in diagnostics, to isolate auth cost.
        stats = getattr(request, "_public_db_diagnostics", None)
        if stats is not None and getattr(request.resolver_match, "view_name", None) in PUBLIC_ROUTES:
            with public_phase(request, "authentication"):
                stats["authenticated"] = bool(request.user.is_authenticated)
        return None

    def __call__(self, request):
        timing = settings.PUBLIC_PERFORMANCE_TIMING
        logging_enabled = settings.PUBLIC_PERFORMANCE_LOGGING
        if not (timing or logging_enabled) or request.method not in ("GET", "HEAD"):
            return self.get_response(request)
        start = perf_counter()
        stats = None
        if settings.PUBLIC_PERFORMANCE_DB_DIAGNOSTICS:
            # Resolve only with detailed diagnostics enabled. Do not collect
            # SQL execution timings on non-allowlisted URLs.
            try:
                route = resolve(request.path_info, urlconf=getattr(request, "urlconf", None)).view_name
            except Resolver404:
                route = None
            if route in PUBLIC_ROUTES:
                stats = {"db_queries": 0, "db_ms": 0.0, "phases": {}, "authenticated": None}
                request._public_db_diagnostics = stats
        if stats is None:
            response = self.get_response(request)
        else:
            def measure(execute, sql, params, many, context):
                started = perf_counter()
                try:
                    return execute(sql, params, many, context)
                finally:
                    stats["db_queries"] += 1
                    stats["db_ms"] += (perf_counter() - started) * 1000
            try:
                with connection.execute_wrapper(measure):
                    response = self.get_response(request)
            finally:
                del request._public_db_diagnostics
        route = getattr(getattr(request, "resolver_match", None), "view_name", None)
        if route not in PUBLIC_ROUTES or response.streaming:
            return response
        duration = round((perf_counter() - start) * 1000, 2)
        if stats is not None:
            stats["db_ms"] = round(stats["db_ms"], 2)
            for phase in stats["phases"].values():
                phase["ms"] = round(phase["ms"], 2)
                phase["db_ms"] = round(phase["db_ms"], 2)
        if timing:
            value = f"app;dur={duration:.2f}"
            # Detailed DB breakdown is local-only in response headers.
            if stats is not None and settings.DEBUG:
                value += f", db;dur={stats['db_ms']:.2f}, db-count;desc=\"{stats['db_queries']}\""
                for name, phase in sorted(stats["phases"].items()):
                    value += f", {name};dur={phase['ms']:.2f}"
            existing = response.get("Server-Timing")
            response["Server-Timing"] = f"{existing}, {value}" if existing else value
        if logging_enabled:
            event = {"event": "public_request_timing", "route": route,
                     "status": response.status_code, "app_ms": duration}
            if stats is not None:
                event.update(stats)
            logger.info(json.dumps(event, separators=(",", ":")))
        return response

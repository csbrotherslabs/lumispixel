"""Opt-in public request diagnostics: fixed route labels, no request data."""
import json
import logging
from contextlib import contextmanager
from functools import wraps
from time import perf_counter
from django.conf import settings
from django.db import connection, connections
from django.urls import Resolver404, resolve

logger = logging.getLogger("lumispixel.public_performance")
PUBLIC_ROUTES = frozenset({
    "core:index", "core:pricing", "core:products", "core:for_photographers",
    "core:gallery_demo", "galleries:client_galleries", "ai_engine:photo_search",
    "ai_engine:editing_culling", "photographers:websites", "clients:for_clients",
    "marketplace:find_photographer", "accounts:get-started", "accounts:login",
})
PHASES = frozenset({"authentication", "pricing", "pricing_read", "pricing_format", "page_render", "workspace_navigation", "internal_navigation", "notifications",
                    "dashboard_subscription", "dashboard_data", "dashboard_onboarding", "dashboard_storage",
                    "gallery_access_policy", "gallery_access_tracking", "gallery_page_data", "gallery_interactions", "gallery_store"})

# Fixed, sanitized metrics for the catalog read only. Enabled by the existing
# opt-in detailed diagnostics, and only in DEBUG.
CATALOG_DB_TIMINGS = ("pricing_connect", "pricing_health", "pricing_cursor",
                      "pricing_sql", "pricing_read_other", "pricing_q1",
                      "pricing_q2", "pricing_q3", "pricing_q4", "pricing_q_other")
CATALOG_DB_COUNTS = ("pricing_connect_count", "pricing_cursor_count",
                     "pricing_health_count", "pricing_sql_count")


@contextmanager
def profile_catalog_db(request):
    """Observe the synchronous catalog read on this thread's DB wrapper.

    No early connection, extra query, connection close, or class-level patch.
    Nested method spans are exclusive, so cursor/connection/execute costs do
    not overlap. The residual includes ORM construction, fetching and grouping.
    """
    stats = getattr(request, "_public_db_diagnostics", None)
    if stats is None or not settings.DEBUG or not stats.get("catalog_db_enabled"):
        yield
        return

    db = connections["default"]
    durations = dict.fromkeys(CATALOG_DB_TIMINGS, 0.0)
    counts = dict.fromkeys(CATALOG_DB_COUNTS, 0)
    stack = []
    saved = {}
    absent = object()

    @contextmanager
    def span(name):
        frame = [perf_counter(), 0.0]
        stack.append(frame)
        try:
            yield
        finally:
            elapsed = (perf_counter() - frame[0]) * 1000
            stack.pop()
            durations[name] += max(0.0, elapsed - frame[1])
            if stack:
                stack[-1][1] += elapsed

    def instrument(method, name, count_name):
        original = getattr(db, method)
        saved[method] = db.__dict__.get(method, absent)

        @wraps(original)
        def measured(*args, **kwargs):
            counts[count_name] += 1
            with span(name):
                return original(*args, **kwargs)
        setattr(db, method, measured)

    def execute(next_execute, sql, params, many, context):
        counts["pricing_sql_count"] += 1
        ordinal = counts["pricing_sql_count"]
        key = f"pricing_q{ordinal}" if ordinal <= 4 else "pricing_q_other"
        before = durations["pricing_sql"]
        try:
            with span("pricing_sql"):
                return next_execute(sql, params, many, context)
        finally:
            durations[key] += durations["pricing_sql"] - before

    started = perf_counter()
    try:
        instrument("connect", "pricing_connect", "pricing_connect_count")
        instrument("close_if_health_check_failed", "pricing_health", "pricing_health_count")
        instrument("cursor", "pricing_cursor", "pricing_cursor_count")
        with db.execute_wrapper(execute):
            yield
    finally:
        for method, previous in saved.items():
            if previous is absent:
                delattr(db, method)
            else:
                setattr(db, method, previous)
        total = (perf_counter() - started) * 1000
        durations["pricing_read_other"] = max(0.0, total - sum(
            durations[key] for key in ("pricing_connect", "pricing_health",
                                      "pricing_cursor", "pricing_sql")
        ))
        # One real catalog read per public document. Sum if a future view
        # renders twice, with query ordinals remaining local to each read.
        metrics = stats.setdefault("catalog_db", {})
        for key, value in {**durations, **counts}.items():
            metrics[key] = metrics.get(key, 0) + value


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
                if settings.DEBUG and route in {"core:index", "core:pricing"}:
                    stats["catalog_db_enabled"] = True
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
            stats.pop("catalog_db_enabled", None)
            if "catalog_db" in stats:
                for key in CATALOG_DB_TIMINGS:
                    stats["catalog_db"][key] = round(stats["catalog_db"][key], 2)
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
                for name, metric in sorted(stats.get("catalog_db", {}).items()):
                    if name in CATALOG_DB_TIMINGS:
                        value += f", {name};dur={metric:.2f}"
                    elif name in CATALOG_DB_COUNTS:
                        value += f', {name};desc="{metric}"'
            existing = response.get("Server-Timing")
            response["Server-Timing"] = f"{existing}, {value}" if existing else value
        if logging_enabled:
            event = {"event": "public_request_timing", "route": route,
                     "status": response.status_code, "app_ms": duration}
            if stats is not None:
                event.update(stats)
            logger.info(json.dumps(event, separators=(",", ":")))
        return response

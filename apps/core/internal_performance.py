"""IP1: opt-in, synchronous development request diagnostics.

Installed only by config.settings_internal_performance. No response headers,
raw URLs, SQL, parameters, user identifiers, or cross-request caching.
"""
import json
import logging
from contextlib import ExitStack, contextmanager
from functools import wraps
from time import perf_counter

from django.conf import settings
from django.contrib.auth.middleware import AuthenticationMiddleware, get_user
from django.db import connections
from django.template.backends.django import DjangoTemplates
from django.urls import Resolver404, resolve
from django.utils.functional import SimpleLazyObject

from apps.core.public_performance import public_phase

logger = logging.getLogger("lumispixel.internal_performance")

WORKSPACE = frozenset({
    "dashboard", "galleries", "all_galleries", "gallery_workspace", "album_workspace", "gallery_preview", "gallery_thumbnail_refresh",
    "clients", "client_detail", "crm", "leads", "calendar", "schedule", "bookings",
    "booking_detail", "financial_overview", "transactions", "invoices", "invoice_view",
    "workflows", "team_overview", "team_members", "team_roles", "settings", "billing",
    "profile", "analytics", "gallery_analytics", "gallery_archive", "ai_processing",
})
INTERNAL = frozenset({
    "dashboard", "customers", "customer_detail", "tickets", "ticket_detail",
    "employees", "employee_detail", "ai_operations", "storage_operations",
    "billing_operations", "approvals", "approval_detail", "audit", "audit_detail",
    "system", "automation_center", "email_exceptions", "email_operations",
    "email_delivery_detail",
})
DIRECT = frozenset(
    {"photographer_workspace:" + name for name in WORKSPACE}
    | {"internal_ops:" + name for name in INTERNAL}
    | {"clients:dashboard", "clients:account-settings", "accounts:account-settings",
       "galleries:stable_gallery_access", "galleries:client_gallery_access",
       "galleries:client_gallery_photo_media", "photographer_workspace:gallery_photo_media",
       "client_contracts"}
)
GALLERY_DOCUMENTS = frozenset({"galleries:stable_gallery_access", "galleries:client_gallery_access"})
PREFIX = "/photographer/workspace/"


def _resolve(request, path):
    return resolve(path, urlconf=getattr(request, "urlconf", None))


def route_label(request):
    """Return only allowlisted route names; never emit path or resolver kwargs.

    Scoped workspace routing temporarily replaces resolver_match then restores
    it. Resolve the inner route for diagnostics without invoking it or granting
    access. Outer authorization and route dispatch remain untouched.
    """
    try:
        match = _resolve(request, request.path_info)
        scoped = match.view_name in {"studio_workspace_entry", "studio_workspace_module"}
        path = request.path_info
        if scoped:
            remainder = match.kwargs.get("workspace_path", "")
            if remainder.startswith("external/"):
                return None
            path = PREFIX + remainder
            match = _resolve(request, path)
        name = match.view_name
        # The root URLconf declares workspace settings without a name.
        if path == PREFIX + "settings/":
            name = "photographer_workspace:settings"
        if name not in DIRECT:
            return None
        if scoped and not (name.startswith("photographer_workspace:") or name == "client_contracts"):
            return None
        variant = "scoped" if scoped else ("legacy" if path.startswith(PREFIX) else "direct")
        if name in GALLERY_DOCUMENTS and request.GET.get("thumbnail_refresh") == "1":
            variant = "thumbnail_refresh"
        return name, variant
    except Resolver404:
        return None


@contextmanager
def database_metrics(db, stats):
    """Observe actual synchronous DB calls without opening a connection.

    Method durations are inclusive (cursor can include health/connect); SQL
    execute timing excludes ORM construction and row fetching. No SQL text,
    parameters, aliases, database names, or connection details are retained.
    """
    absent = object()
    saved = {}
    metrics = stats["database"]

    def instrument(method, label):
        original = getattr(db, method)
        saved[method] = db.__dict__.get(method, absent)

        @wraps(original)
        def measured(*args, **kwargs):
            start = perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                metrics[label + "_count"] += 1
                metrics[label + "_ms"] += (perf_counter() - start) * 1000

        setattr(db, method, measured)

    def execute(next_execute, sql, params, many, context):
        start = perf_counter()
        try:
            return next_execute(sql, params, many, context)
        finally:
            stats["db_queries"] += 1
            stats["db_ms"] += (perf_counter() - start) * 1000

    try:
        instrument("connect", "connect")
        instrument("close_if_health_check_failed", "health")
        instrument("cursor", "cursor")
        with db.execute_wrapper(execute):
            yield
    finally:
        for method, previous in saved.items():
            if previous is absent:
                delattr(db, method)
            else:
                setattr(db, method, previous)


class ProfiledAuthenticationMiddleware(AuthenticationMiddleware):
    """Time Django's normal lazy user resolution without forcing a DB read."""

    def process_request(self, request):
        super().process_request(request)
        if getattr(request, "_public_db_diagnostics", None) is not None:
            def measured_user():
                with public_phase(request, "authentication"):
                    return get_user(request)
            request.user = SimpleLazyObject(measured_user)


class ProfiledDjangoTemplates(DjangoTemplates):
    """Time actual top-level template rendering including context processors."""

    @staticmethod
    def _profile(template):
        render = template.render

        @wraps(render)
        def measured(context=None, request=None):
            with public_phase(request, "page_render"):
                return render(context, request)

        template.render = measured
        return template

    def get_template(self, template_name):
        return self._profile(super().get_template(template_name))

    def from_string(self, template_code):
        return self._profile(super().from_string(template_code))


class ViewBoundaryMiddleware:
    """Mark entry to view dispatch, after earlier process_view hooks."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        stats = getattr(request, "_public_db_diagnostics", None)
        if stats is not None:
            stats["view_started"] = perf_counter()
        return None


class InternalPerformanceMiddleware:
    """Scope diagnostics to known GET documents and selected media endpoints."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.DEBUG or request.method != "GET":
            return self.get_response(request)
        label = route_label(request)
        if label is None:
            return self.get_response(request)
        start = perf_counter()
        stats = {
            "db_queries": 0, "db_ms": 0.0, "phases": {},
            "database": {key + suffix: 0 for key in ("connect", "health", "cursor")
                         for suffix in ("_count", "_ms")},
        }
        # Existing phase helpers are request-local and inactive by default.
        # The dedicated settings disable the public profiler to avoid overlap.
        request._public_db_diagnostics = stats
        try:
            with ExitStack() as stack:
                for alias in connections:
                    stack.enter_context(database_metrics(connections[alias], stats))
                response = self.get_response(request)
        finally:
            del request._public_db_diagnostics

        end = perf_counter()
        view_started = stats.pop("view_started", None)
        for phase in stats["phases"].values():
            phase["ms"] = round(phase["ms"], 2)
            phase["db_ms"] = round(phase["db_ms"], 2)
        for key in stats["database"]:
            if key.endswith("_ms"):
                stats["database"][key] = round(stats["database"][key], 2)
        stats["db_ms"] = round(stats["db_ms"], 2)
        html = (not response.streaming
                and response.get("Content-Type", "").split(";", 1)[0].lower() == "text/html")
        db = connections["default"].settings_dict
        tab = None
        if label[0] == "photographer_workspace:gallery_workspace":
            allowed = {"overview", "photos", "albums", "ai-tools", "client-access", "store", "downloads", "activity", "settings"}
            requested = request.GET.get("tab", "overview")
            tab = requested if requested in allowed else "other"
        event = {
            "event": "internal_request_timing", "route": label[0], "variant": label[1], "tab": tab,
            "status": response.status_code, "app_ms": round((end - start) * 1000, 2),
            "pre_view_ms": round((view_started - start) * 1000, 2) if view_started is not None else None,
            "view_to_response_ms": round((end - view_started) * 1000, 2) if view_started is not None else None,
            "html_bytes": len(response.content) if html else None,
            "streaming": response.streaming,
            "target_mode": getattr(settings, "IP1_TARGET_MODE", "unspecified"),
            "gallery_storage": settings.GALLERY_STORAGE_BACKEND,
            "connection_policy": {
                "engine": db["ENGINE"].rsplit(".", 1)[-1],
                "max_age": db.get("CONN_MAX_AGE"),
                "health_checks": bool(db.get("CONN_HEALTH_CHECKS")),
                "transaction_pooling": bool(getattr(settings, "DB_TRANSACTION_POOLING", False)),
            },
            **stats,
        }
        logger.info(json.dumps(event, separators=(",", ":")))
        return response

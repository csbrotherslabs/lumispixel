"""Compare connection lifetimes through one local, synchronous WSGI worker."""
import io
import json
import re
from statistics import median
from time import perf_counter
from wsgiref.util import setup_testing_defaults

from django.conf import settings
from django.core.handlers.wsgi import WSGIHandler
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.test.utils import override_settings

from scripts.profile_public_http import CATALOG_ROUTES, ROUTES, parse_timing


def sample_document(handler, path):
    """Exercise actual middleware, templates and request_finished; no socket."""
    environ = {}
    setup_testing_defaults(environ)
    environ.update({
        "REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": "",
        "SERVER_NAME": "127.0.0.1", "SERVER_PORT": "8765",
        "HTTP_HOST": "127.0.0.1:8765", "wsgi.input": io.BytesIO(),
        "wsgi.multithread": False, "wsgi.multiprocess": False,
    })
    meta = {}

    def start_response(status, headers, exc_info=None):
        meta["status"] = int(status.split()[0])
        meta["headers"] = {name.lower(): value for name, value in headers}

    started = perf_counter()
    response = handler(environ, start_response)
    try:
        headers_ms = (perf_counter() - started) * 1000
        if meta.get("status") != 200 or response.streaming:
            raise CommandError(f"{path}: expected a non-streaming HTTP 200 document.")
        headers = meta["headers"]
        if headers.get("content-type", "").split(";")[0].strip().lower() != "text/html":
            raise CommandError(f"{path}: expected HTML.")
        metrics = parse_timing(headers.get("server-timing"), path, require_db_detail=True)
        body = b"".join(response)
        if path in CATALOG_ROUTES:
            codes = set(re.findall(rb'data-pricing-plan="([a-z0-9_-]+)"', body))
            if not {b"free", b"pro", b"studio", b"enterprise"} <= codes:
                raise CommandError(f"{path}: launch catalog incomplete.")
            if metrics["pricing_sql_count"] != 4 or metrics["db_queries"] != 4:
                raise CommandError(f"{path}: unexpected catalog query count.")
        elif metrics["db_queries"] != 0:
            raise CommandError(f"{path}: expected a zero-query control route.")
    finally:
        # WSGI servers close the iterable. Django sends request_finished here,
        # which runs close_old_connections and enforces CONN_MAX_AGE.
        response.close()
    return {
        **metrics, "status": 200, "document_bytes": len(body),
        "wsgi_headers_ms": round(headers_ms, 3),
        "wsgi_complete_ms": round((perf_counter() - started) * 1000, 3),
    }


def summarize(rows):
    keys = set.intersection(*(set(row) for row in rows)) - {"status"}
    return {key: round(median(row[key] for row in rows), 3) for key in sorted(keys)}


def run_scenario(handler, db, *, max_age, count):
    db.close()
    db.settings_dict["CONN_MAX_AGE"] = max_age
    rows = {path: [] for path in ROUTES}
    try:
        for _ in range(count):
            for path in ROUTES:
                row = sample_document(handler, path)
                # Observation after response.close(), not a driver or server PID.
                row["connection_retained"] = int(db.connection is not None)
                rows[path].append(row)
        return {
            "conn_max_age_seconds": max_age,
            "routes": {path: {
                "median": summarize(samples),
                "first": samples[0],
                "subsequent_median": summarize(samples[1:]),
                "samples": samples,
            } for path, samples in rows.items()},
        }
    finally:
        db.close()


class Command(BaseCommand):
    help = "Compare direct connection lifetimes in a DEBUG-only single WSGI worker."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--samples", type=int, default=5)
        parser.add_argument("--configured-pool", action="store_true",
                            help="Measure only an already configured development transaction pool.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Connection experiment requires a local DEBUG environment.")
        count = options["samples"]
        if not 3 <= count <= 20:
            raise CommandError("--samples must be between 3 and 20.")
        db = connection
        if db.vendor != "postgresql" or db.in_atomic_block:
            raise CommandError("Use the intended development PostgreSQL database outside transactions.")
        config = db.settings_dict
        transaction_pool = bool(getattr(settings, "DB_TRANSACTION_POOLING", False))
        driver_pool = bool(config.get("OPTIONS", {}).get("pool"))
        if driver_pool:
            raise CommandError("Driver pooling already enabled; this direct-lifetime experiment cannot isolate it.")
        if transaction_pool != options["configured_pool"]:
            raise CommandError(
                "For direct mode use the direct development database. For an already configured "
                "development transaction pool explicitly pass --configured-pool."
            )
        if transaction_pool and (
            config["CONN_MAX_AGE"] != 0 or not config.get("DISABLE_SERVER_SIDE_CURSORS")
            or config.get("OPTIONS", {}).get("prepare_threshold", "missing") is not None
        ):
            raise CommandError("Configured transaction pool does not meet the existing connection safeguards.")

        original_age = config["CONN_MAX_AGE"]
        report = {
            "schema_version": 1, "profile": "single_sync_wsgi_worker",
            "backend": "postgresql", "samples_per_route": count,
            "configured_conn_max_age_seconds": original_age,
            "health_checks_enabled": bool(config.get("CONN_HEALTH_CHECKS")),
            "transaction_pool_configured": transaction_pool,
            "server_side_cursors_disabled": bool(config.get("DISABLE_SERVER_SIDE_CURSORS")),
            "prepared_statements_disabled": config.get("OPTIONS", {}).get("prepare_threshold", "missing") is None,
            "scenarios": {},
        }
        try:
            with override_settings(PUBLIC_PERFORMANCE_TIMING=True,
                                   PUBLIC_PERFORMANCE_LOGGING=False,
                                   PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=True):
                handler = WSGIHandler()
                # Warm the template/URL path for both conditions; close the DB
                # before the first measured request of each scenario.
                db.close()
                config["CONN_MAX_AGE"] = 0
                for path in ROUTES:
                    sample_document(handler, path)
                modes = (("configured_transaction_pool", 0),) if transaction_pool else (
                    ("close_each_request", 0), ("persistent_60_seconds", 60),
                )
                for name, age in modes:
                    report["scenarios"][name] = run_scenario(handler, db, max_age=age, count=count)
        except CommandError:
            raise
        except Exception as exc:
            # Do not disclose exception arguments that could include a DSN.
            raise CommandError(f"Connection experiment failed: {type(exc).__name__}.") from None
        finally:
            try:
                db.close()
            finally:
                config["CONN_MAX_AGE"] = original_age
        self.stdout.write(json.dumps(report, indent=2))

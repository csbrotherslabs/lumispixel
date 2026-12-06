"""Local read-only timing of the exact public pricing catalog path."""
import json
import re
from statistics import median
from time import perf_counter
from types import SimpleNamespace

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection

from apps.core.context_processors import pricing_catalog


QUERY_ORDER = ("plans", "prices", "allowances", "entitlements")
SQLSTATE_HINTS = {
    "42P01": "missing relation; check billing migration status and database selection",
    "42703": "missing column; check billing migration status and schema",
    "42501": "insufficient database privilege",
    "34000": "invalid cursor; inspect connection/pooler configuration",
    "26000": "invalid prepared statement; inspect connection/pooler configuration",
    "42P05": "duplicate prepared statement; inspect connection/pooler configuration",
    "3F000": "invalid schema; check development database configuration",
    "25P02": "transaction is already aborted",
    "42601": "SQL syntax error",
}


def catalog_error(exc, stage, *, cold):
    # Django wraps the driver's exception. Only expose a validated SQLSTATE,
    # never the database's message, query, parameters, host or connection URL.
    cause = exc.__cause__
    code = getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)
    if not isinstance(code, str) or not re.fullmatch(r"[0-9A-Z]{5}", code):
        code = "unavailable"
    state = "cold" if cold else "warm"
    hint = SQLSTATE_HINTS.get(code, "inspect the failing stage and development database configuration")
    return CommandError(
        f"Catalog profiling failed: {type(exc).__name__}; "
        f"backend={connection.vendor}; state={state}; stage={stage}; "
        f"SQLSTATE={code}; {hint}."
    )


def sample_catalog(*, cold):
    stage = "connection_close"
    try:
        if cold:
            connection.close()
        stage = "connection_open"
        started = perf_counter()
        connection.ensure_connection()
        connection_ms = (perf_counter() - started) * 1000
    except DatabaseError as exc:
        raise catalog_error(exc, stage, cold=cold) from None
    queries = []

    stats = {"db_queries": 0, "db_ms": 0.0, "phases": {}}
    request = SimpleNamespace(_public_db_diagnostics=stats)

    def measure(execute, sql, params, many, context):
        before = perf_counter()
        stage = QUERY_ORDER[len(queries)] if len(queries) < len(QUERY_ORDER) else "additional_query"
        try:
            return execute(sql, params, many, context)
        except DatabaseError as exc:
            raise catalog_error(exc, stage, cold=cold) from None
        finally:
            duration = (perf_counter() - before) * 1000
            queries.append(duration)
            stats["db_queries"] += 1
            stats["db_ms"] += duration

    started = perf_counter()
    try:
        with connection.execute_wrapper(measure):
            catalog = pricing_catalog(include_comparison=True, request=request)
    except DatabaseError as exc:
        # Cursor acquisition, row fetching and other work can fail outside
        # execute_wrapper. Do not guess the specific statement in that case.
        raise catalog_error(exc, "catalog_outside_execute", cold=cold) from None
    elapsed = (perf_counter() - started) * 1000
    if not catalog:
        raise CommandError("Public catalog is empty; timings cannot represent normal pricing.")
    if len(queries) != 4:
        raise CommandError("Unexpected populated catalog query count; investigate before acceptance.")
    return {
        "connection_ms": round(connection_ms, 3),
        "catalog_ms": round(elapsed, 3),
        "total_ms": round(connection_ms + elapsed, 3),
        "query_ms": round(sum(queries), 3),
        "query_count": len(queries),
        "query_ms_by_order": [round(value, 3) for value in queries],
        "pricing_read_ms": round(stats["phases"]["pricing_read"]["ms"], 3),
        "pricing_format_ms": round(stats["phases"]["pricing_format"]["ms"], 3),
        "plan_count": len(catalog),
    }


def summarize(samples):
    return {
        key: round(median(row[key] for row in samples), 3)
        for key in ("connection_ms", "catalog_ms", "total_ms", "query_ms",
                    "query_count", "pricing_read_ms", "pricing_format_ms", "plan_count")
    } | {
        "query_ms_by_order": [
            round(median(row["query_ms_by_order"][i] for row in samples), 3)
            for i in range(4)
        ],
    }


class Command(BaseCommand):
    help = "Profile public billing catalog connection, SQL and formatting locally; no writes."

    def add_arguments(self, parser):
        parser.add_argument("--samples", type=int, default=5)

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("This profiler is restricted to local DEBUG environments.")
        count = options["samples"]
        if not 3 <= count <= 20:
            raise CommandError("--samples must be between 3 and 20.")
        if connection.in_atomic_block:
            raise CommandError("Run outside a transaction; cold samples close the connection.")
        samples = {"cold": [], "warm": []}
        try:
            # Each pair starts with an explicitly reopened Django connection.
            # Poolers may reuse their upstream connection; DB caches are not flushed.
            for _ in range(count):
                samples["cold"].append(sample_catalog(cold=True))
                samples["warm"].append(sample_catalog(cold=False))
        except DatabaseError as exc:
            raise CommandError("Catalog profiling failed: " + type(exc).__name__) from None
        finally:
            connection.close()
        self.stdout.write(json.dumps({
            "schema_version": 1,
            "backend": connection.vendor,
            "samples_per_state": count,
            "query_order": list(QUERY_ORDER),
            "median": {state: summarize(rows) for state, rows in samples.items()},
            "samples": samples,
        }, indent=2))

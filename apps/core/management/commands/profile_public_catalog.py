"""Local read-only timing of the exact public pricing catalog path."""
import json
from statistics import median
from time import perf_counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection

from apps.core.context_processors import pricing_catalog


def sample_catalog(*, cold):
    if cold:
        connection.close()
    started = perf_counter()
    connection.ensure_connection()
    connection_ms = (perf_counter() - started) * 1000
    queries = []

    def measure(execute, sql, params, many, context):
        before = perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            queries.append((perf_counter() - before) * 1000)

    request = type("ProfileRequest", (), {})()
    stats = {"db_queries": 0, "db_ms": 0.0, "phases": {}}
    request._public_db_diagnostics = stats

    def measure_phase(execute, sql, params, many, context):
        before = perf_counter()
        try:
            return measure(execute, sql, params, many, context)
        finally:
            stats["db_queries"] += 1
            stats["db_ms"] += (perf_counter() - before) * 1000

    started = perf_counter()
    with connection.execute_wrapper(measure_phase):
        catalog = pricing_catalog(include_comparison=True, request=request)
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
            "query_order": ["plans", "prices", "allowances", "entitlements"],
            "median": {state: summarize(rows) for state, rows in samples.items()},
            "samples": samples,
        }, indent=2))

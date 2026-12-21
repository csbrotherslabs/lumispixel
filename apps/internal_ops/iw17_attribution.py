"""Test-only, privacy-minimized phase attribution; no production middleware hooks."""
from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from statistics import median
from time import perf_counter, thread_time
from urllib.parse import urlsplit
from wsgiref.util import setup_testing_defaults

from .iw17_performance_metrics import QueryMeasurement, percentile

HEADER = "X-IW17-Test-Timing"
FIELDS = ("application_us", "thread_cpu_us", "sql_execute_us", "connect_us",
          "queries", "connections")
MAX_US = 900_000_000  # bounded diagnostic payload, not a latency budget


def encode_timing(values):
    return ",".join(str(values[key]) for key in FIELDS)


def decode_timing(value):
    if not isinstance(value, str) or len(value) > 72:
        raise ValueError("Missing or invalid test attribution")
    parts = value.split(",")
    if len(parts) != len(FIELDS) or any(not p.isascii() or not p.isdigit() for p in parts):
        raise ValueError("Invalid test attribution")
    result = dict(zip(FIELDS, map(int, parts)))
    for key, amount in result.items():
        if amount > (100_000 if key in ("queries", "connections") else MAX_US):
            raise ValueError("Invalid test attribution")
    # CPU accounting granularity can exceed wall time briefly, especially on Windows.
    if any(result[key] > result["application_us"] + 2 for key in
           ("sql_execute_us", "connect_us")):
        raise ValueError("Inconsistent test attribution")
    return result


def measure_response(db, operation):
    """Time one thread-local DB wrapper; connect/execute can overlap.

    Observe actual new connection calls, not all ensure_connection checks.
    Never retain SQL, cursor contents, body, user identity or connection info.
    """
    queries = QueryMeasurement()
    count, connect_us = 0, 0
    connect = db.connect

    def observed_connect(*args, **kwargs):
        nonlocal count, connect_us
        started = perf_counter()
        try:
            return connect(*args, **kwargs)
        finally:
            count += 1
            connect_us += (perf_counter() - started) * 1_000_000

    # The DB wrapper belongs to the current request thread. Restore even on
    # errors, and preserve whether the method was originally shadowed.
    had_instance_method = "connect" in vars(db)
    original = vars(db).get("connect")
    db.connect = observed_connect
    started, cpu = perf_counter(), thread_time()
    try:
        with db.execute_wrapper(queries):
            response = operation()
    finally:
        if had_instance_method:
            db.connect = original
        else:
            del db.connect
    cpu_us = round((thread_time() - cpu) * 1_000_000)
    wall_us = round((perf_counter() - started) * 1_000_000)
    return response, {"application_us": wall_us, "thread_cpu_us": cpu_us,
                      "sql_execute_us": round(queries.elapsed_ms * 1000),
                      "connect_us": round(connect_us), "queries": queries.calls,
                      "connections": count}


class IsolatedTimingMiddleware:
    """Installed ONLY by explicit isolated capacity tests, not deployment settings."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        import os
        if os.environ.get("IW17_CAPACITY_PROFILE") not in ("attribution", "connection_reuse", "iw18_multiprocess"):
            return self.get_response(request)
        from django.db import connections
        from .iw3_fixtures import assert_test_database
        assert_test_database()
        if request.META.get("REMOTE_ADDR") != "127.0.0.1":
            raise RuntimeError("Attribution requires numeric loopback")
        response, measured = measure_response(connections["default"],
                                              lambda: self.get_response(request))
        response[HEADER] = encode_timing(measured)
        return response


@dataclass(frozen=True)
class PhaseSample:
    role: str
    scenario: str
    total_ms: float
    tcp_ms: float
    headers_ms: float
    body_bytes: int
    server: dict


def phase_summary(samples):
    """Same-request paired phases; never subtract unrelated percentile values."""
    by_operation = defaultdict(list)
    for sample in samples:
        total, tcp, headers = sample.total_ms, sample.tcp_ms, sample.headers_ms
        if not all(isfinite(v) and v >= 0 for v in (total, tcp, headers)) or not tcp <= headers <= total:
            raise ValueError("Invalid client phase observation")
        server = decode_timing(encode_timing(sample.server))
        if not 0 <= sample.body_bytes <= 4 * 1024 * 1024:
            raise ValueError("Invalid client body count")
        row = {"client_total_ms": total, "tcp_ms": tcp, "headers_after_tcp_ms": headers-tcp,
               "body_read_ms": total-headers, "body_bytes": sample.body_bytes,
               **{k.replace("_us", "_ms"): v/1000 if k.endswith("_us") else v
                  for k, v in server.items()}}
        by_operation[sample.role, sample.scenario].append(row)
    output = []
    for (role, scenario), rows in sorted(by_operation.items()):
        slow = sorted(rows, key=lambda r: r["client_total_ms"])[-max(1, (len(rows)+19)//20):]
        values = {}
        for key in rows[0]:
            observations = [r[key] for r in rows]
            values[key] = {"p50": median(observations), "p95": percentile(observations, .95),
                           "max": max(observations),
                           "slowest_5pct_median": median(r[key] for r in slow)}
        output.append({"role": role, "scenario": scenario, "samples": len(rows),
                       "tail_samples": len(slow), "phases": values})
    return output


def capacity_disposition(stages, planned):
    """No apparent qualification from an OK test exit or missing stages."""
    rows = {row["stage"]: row for row in stages}
    if len(rows) != len(stages) or set(rows) != set(planned):
        raise ValueError("Missing, duplicate or unexpected stage")
    measured = [rows[name] for name in planned if rows[name]["state"] == "measured"]
    failures = [row["stage"] for row in stages if row.get("validation_failed") or
                (row["state"] == "measured" and (row["unexpected"] or row["headroom_stop"]
                 or not row["attempted"] or row.get("report_admission_unique") is False
                 or row.get("phase_coverage_complete") is False))]
    breaches = [{"stage": row["stage"], "operations": row["observed_budget_breaches"]}
                for row in measured if row["observed_budget_breaches"]]
    incomplete = [name for name in planned if rows[name]["state"] != "measured"
                  or not rows[name].get("budget_complete")
                  or (rows[name].get("requested_seconds") and not rows[name].get("duration_reached"))]
    status = ("failed" if failures else "budget_breach" if breaches else
              "incomplete" if incomplete else "within_observed_budgets")
    return {"status": status, "failed_stages": failures, "breaches": breaches,
            "incomplete_stages": incomplete}


def direct_request(app, path, cookie, operation):
    """Exercise standard WSGI lifecycle; consume and close the response."""
    parsed = urlsplit(path)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/") or parsed.fragment:
        raise ValueError("Expected server-owned relative path")
    environ = {}
    setup_testing_defaults(environ)
    environ.update(REQUEST_METHOD="GET", PATH_INFO=parsed.path, QUERY_STRING=parsed.query,
        SERVER_NAME="127.0.0.1", SERVER_PORT="80", HTTP_HOST="127.0.0.1",
        REMOTE_ADDR="127.0.0.1", HTTP_COOKIE=cookie, **{"wsgi.input": BytesIO(b""), "wsgi.multithread": True})
    meta = {}

    def start_response(status, headers, exc_info=None):
        meta["status"] = int(status.split(" ", 1)[0])
        meta["headers"] = {key.lower(): value for key, value in headers}
        # WSGIHandler yields bytes, never uses the legacy write callable.
        return lambda _: None

    started = perf_counter()
    response = app(environ, start_response)
    headers_ms = (perf_counter()-started)*1000
    try:
        count = 0
        for chunk in response:
            count += len(chunk)
            if count > 4*1024*1024:
                return "response_too_large", None
        total_ms = (perf_counter()-started)*1000
        if meta.get("status") != operation.expected:
            return "unexpected_status", None
        if operation.expected == 200 and "no-store" not in meta["headers"].get("cache-control", "").lower():
            return "missing_no_store", None
        try:
            server = decode_timing(meta["headers"].get(HEADER.lower()))
        except ValueError:
            return "missing_or_invalid_attribution", None
        # TCP is not applicable here (zero sentinel); total is direct WSGI
        # processing, not HTTP latency. Existing HTTP budgets remain separate.
        return "ok", PhaseSample(operation.role, operation.scenario,
                                 total_ms, 0, headers_ms, count, server)
    finally:
        response.close()

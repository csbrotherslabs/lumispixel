"""Read-only, signed-out loopback document profiling; no third-party dependencies."""
import argparse
import http.client
import json
import math
import re
from statistics import median
from time import perf_counter

ROUTES = ("/", "/products/", "/pricing/", "/get-started/")
CATALOG_ROUTES = frozenset({"/", "/pricing/"})
PHASES = frozenset({"authentication", "pricing", "pricing_read", "pricing_format",
                    "page_render", "workspace_navigation", "internal_navigation",
                    "notifications"})
CATALOG_DB_TIMINGS = frozenset({"pricing_connect", "pricing_health", "pricing_cursor",
                                "pricing_sql", "pricing_read_other", "pricing_q1",
                                "pricing_q2", "pricing_q3", "pricing_q4", "pricing_q_other"})
CATALOG_DB_COUNTS = frozenset({"pricing_connect_count", "pricing_cursor_count",
                               "pricing_health_count", "pricing_sql_count"})
DURATION_NAMES = PHASES | {"app", "db"} | CATALOG_DB_TIMINGS


def parse_timing(value, path="/", *, require_db_detail=False):
    """Extract only the middleware's fixed numeric fields, never arbitrary headers."""
    if not value:
        raise ValueError(f"{path}: Server-Timing header absent; check server port and PUBLIC_PERFORMANCE_TIMING.")
    result = {}
    for part in (value or "").split(","):
        part = part.strip()
        duration = re.fullmatch(r"([a-z_][a-z_0-9]*);dur=([0-9]+(?:\.[0-9]+)?)", part)
        count = re.fullmatch(r'([a-z_-]+);desc="([0-9]+)"', part)
        if duration and duration[1] in DURATION_NAMES:
            name = duration[1] + "_ms"
            number = float(duration[2])
        elif count and count[1] in CATALOG_DB_COUNTS | {"db-count"}:
            name = "db_queries" if count[1] == "db-count" else count[1]
            number = int(count[2])
        else:
            continue
        if name in result or not math.isfinite(number):
            raise ValueError("Invalid or ambiguous Server-Timing metric.")
        result[name] = number
    required = {"app_ms", "db_ms", "db_queries", "authentication_ms", "pricing_ms"}
    if path in CATALOG_ROUTES:
        required.update(("page_render_ms", "pricing_read_ms", "pricing_format_ms"))
        if require_db_detail:
            required.update(name + "_ms" for name in CATALOG_DB_TIMINGS)
            required.update(CATALOG_DB_COUNTS)
    missing = required - result.keys()
    if missing:
        raise ValueError(
            f"{path}: missing timing fields: {', '.join(sorted(missing))}; "
            f"recognized fields: {', '.join(sorted(result)) or 'none'}. "
            "Check DEBUG, all three diagnostics flags, and route instrumentation."
        )
    return result


def sample(path, port, *, require_db_detail=False):
    # No cookie jar, redirect following, proxies, credentials, or external targets.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        start = perf_counter()
        conn.connect()
        connected = perf_counter()
        conn.request("GET", path, headers={"Connection": "close", "Accept-Encoding": "identity"})
        response = conn.getresponse()
        headers = perf_counter()
        if response.status != 200:
            raise ValueError(f"{path}: expected HTTP 200; received {response.status}.")
        timing = parse_timing(response.getheader("Server-Timing"), path, require_db_detail=require_db_detail)
        if response.getheader("Content-Type", "").split(";")[0].strip().lower() != "text/html":
            raise ValueError(f"{path}: expected an HTML document.")
        body = response.read(5 * 1024 * 1024 + 1)
        end = perf_counter()
        if len(body) > 5 * 1024 * 1024:
            raise ValueError("Document exceeds local diagnostic size limit.")
        if path in CATALOG_ROUTES:
            # Detect the unavailable fallback; never export pricing values or HTML.
            codes = set(re.findall(rb'data-pricing-plan="([a-z0-9_-]+)"', body))
            if not {b"free", b"pro", b"studio", b"enterprise"} <= codes:
                raise ValueError(f"{path}: expected launch catalog is incomplete; verify development data.")
        return {
            "status": response.status,
            "connect_ms": round((connected - start) * 1000, 3),
            "headers_ms": round((headers - start) * 1000, 3),
            "body_ms": round((end - headers) * 1000, 3),
            "total_ms": round((end - start) * 1000, 3),
            "document_bytes": len(body),
            **timing,
            "outside_app_ms": round((headers - start) * 1000 - timing["app_ms"], 3),
            **({"render_excluding_pricing_ms": round(timing["page_render_ms"] - timing["pricing_ms"], 3)}
               if "page_render_ms" in timing else {}),
        }
    finally:
        conn.close()


def collect(port=8000, count=5, *, require_db_detail=False):
    rows = {route: [] for route in ROUTES}
    # Interleave routes so a transient machine-load change does not affect
    # every observation for a single route. Include the first sample.
    for _ in range(count):
        for route in ROUTES:
            rows[route].append(sample(route, port, require_db_detail=True)
                               if require_db_detail else sample(route, port))
    results = {}
    for route, samples in rows.items():
        keys = set.intersection(*(set(row) for row in samples))
        results[route] = {
            "median": {key: round(median(row[key] for row in samples), 3)
                       for key in sorted(keys) if key != "status"},
            "samples": samples,
        }
    return {"schema_version": 2 if require_db_detail else 1, "samples_per_route": count,
            "profile": "anonymous_loopback_document", "routes": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--db-detail", action="store_true",
                        help="Require connection, cursor and per-query timing on catalog routes.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 3 <= args.samples <= 20:
        parser.error("Port must be 1–65535 and samples must be 3–20.")
    try:
        report = collect(args.port, args.samples, require_db_detail=args.db_detail)
    except ValueError as exc:
        parser.exit(1, f"Profile failed: {exc}\n")
    except (OSError, http.client.HTTPException) as exc:
        parser.exit(1, f"Profile failed: {type(exc).__name__}; check the local server.\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

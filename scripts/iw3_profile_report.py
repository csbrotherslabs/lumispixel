"""Compare sanitized IP1 timing logs. No private SQL, paths or identities emitted."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean, median

ROUTES = ("dashboard", "customers", "employees", "tickets", "ai_operations",
          "storage_operations", "billing_operations", "automation_center",
          "email_exceptions", "email_operations", "approvals", "audit", "system")
COMPLEX = {"ai_operations", "storage_operations", "billing_operations", "automation_center", "email_operations"}


def p95(values):
    if len(values) < 30:
        return None
    return sorted(values)[math.ceil(0.95 * len(values))-1]


def read_report(path):
    rows = {route: [] for route in ROUTES}
    targets = set()
    policies = set()
    for line in Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(entry, dict) or entry.get("event") != "internal_request_timing":
            continue
        name = entry.get("route", "")
        if not isinstance(name, str) or not name.startswith("internal_ops:") or name[13:] not in rows:
            continue
        route = name[13:]
        policy = entry.get("connection_policy") or {}
        targets.add((entry.get("target_mode"), entry.get("gallery_storage"),
                     policy.get("engine"), policy.get("transaction_pooling")))
        policies.add((policy.get("max_age"), policy.get("health_checks")))
        rows[route].append(entry)
    if len(targets) != 1 or len(policies) != 1:
        raise ValueError("Use one consistent environment and connection policy per log.")
    result = {}
    for route, entries in rows.items():
        if len(entries) < 31 or any(e.get("status") != 200 or e.get("html_bytes") is None for e in entries):
            raise ValueError(f"{route}: require at least 31 successful HTML samples, including warmup.")
        warm = entries[1:]
        values = [float(e["app_ms"]) for e in warm]
        queries = [int(e["db_queries"]) for e in warm]
        db = [float(e["db_ms"]) for e in warm]
        connects = [float(e["database"]["connect_ms"]) for e in warm]
        if not all(math.isfinite(n) and n >= 0 for n in values+queries+db+connects):
            raise ValueError(f"{route}: invalid measurements")
        result[route] = {"samples": len(warm), "mean_ms": round(mean(values), 2),
                         "median_ms": round(median(values), 2), "p95_ms": round(p95(values), 2),
                         "max_queries": max(queries), "median_db_ms": round(median(db), 2),
                         "median_connect_ms": round(median(connects), 2)}
    return {"target": list(next(iter(targets))), "connection_policy": list(next(iter(policies))),
            "routes": result, "mean_ms": round(mean(r["mean_ms"] for r in result.values()), 2)}


def compare(before, after):
    if before["target"] != after["target"]:
        raise ValueError("Baseline/candidate target environment does not match.")
    for route in ROUTES:
        if before["routes"][route]["samples"] != after["routes"][route]["samples"]:
            raise ValueError("Baseline/candidate sample counts must match for each route.")
    if before["mean_ms"] <= 0:
        raise ValueError("Baseline latency must be positive.")
    reduction = round(100*(1-after["mean_ms"]/before["mean_ms"]), 2)
    checks = {}
    for route, row in after["routes"].items():
        complex_page = route in COMPLEX
        checks[route] = {"p95_pass": row["p95_ms"] <= (800 if complex_page else 400),
                         "query_pass": row["max_queries"] <= (25 if complex_page else 15)}
    return {"baseline": before, "candidate": after, "mean_reduction_pct": reduction,
            "route_checks": checks, "targets_met": reduction >= 50 and
            all(all(item.values()) for item in checks.values()),
            "note": "Same data, identity, workload and hardware must be independently confirmed. App timing is not browser LCP or INP."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--require-targets", action="store_true")
    args = parser.parse_args()
    report = compare(read_report(args.baseline), read_report(args.candidate))
    print(json.dumps(report, indent=2))
    return 1 if args.require_targets and not report["targets_met"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

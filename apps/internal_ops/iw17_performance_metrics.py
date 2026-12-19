"""Privacy-minimized, opt-in IW17 benchmark measurements (no application hooks)."""
from math import ceil, isfinite
from statistics import median
from time import perf_counter, process_time


def percentile(values, fraction):
    """Nearest rank; p99 is the maximum for a 20-sample population."""
    if not values or not 0 < fraction <= 1:
        raise ValueError("Nonempty observations and valid quantile required.")
    if any(not isfinite(v) or v < 0 for v in values):
        raise ValueError("Invalid observation.")
    return sorted(values)[ceil(len(values) * fraction) - 1]


class QueryMeasurement:
    """Django execute wrapper: count/timing only, never retain SQL or parameters."""

    def __init__(self):
        self.calls = 0
        self.elapsed_ms = 0.0

    def __call__(self, execute, sql, params, many, context):
        start = perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            self.calls += 1
            self.elapsed_ms += (perf_counter() - start) * 1000


def observe(connection, operation):
    queries = QueryMeasurement()
    start_cpu, start = process_time(), perf_counter()
    with connection.execute_wrapper(queries):
        result = operation()
    return result, {
        "wall_ms": (perf_counter() - start) * 1000,
        "process_cpu_ms": (process_time() - start_cpu) * 1000,
        "sql_execute_ms": queries.elapsed_ms,
        "queries": queries.calls,
    }


def summarize(samples):
    if not samples:
        raise ValueError("No benchmark observations.")
    output = {"samples": len(samples)}
    for key in ("wall_ms", "process_cpu_ms", "sql_execute_ms", "queries"):
        values = [s[key] for s in samples]
        for label, quantile in (("p50", .5), ("p95", .95), ("p99", .99)):
            # Validate all samples, including median; retain unrounded values
            # for acceptance comparisons to avoid accidental threshold relaxation.
            checked = percentile(values, quantile)
            output[f"{key}_{label}"] = median(values) if label == "p50" else checked
        output[f"{key}_max"] = max(values)
    return output


def plan_summary(explained):
    """Allowlist plan structure/counters; never emit expressions or raw SQL."""
    root = explained[0] if isinstance(explained, list) else explained
    nodes = []
    for key in ("Planning Time", "Execution Time"):
        if key not in root or not isfinite(root[key]) or root[key] < 0:
            raise ValueError("EXPLAIN ANALYZE timing missing.")
    def visit(node):
        result = {"node_type": node["Node Type"]}
        if "Index Name" in node:
            result["index_name"] = node["Index Name"]
        for key in ("Plan Rows", "Actual Rows", "Actual Loops", "Actual Total Time",
                    "Shared Hit Blocks", "Shared Read Blocks", "Temp Read Blocks",
                    "Temp Written Blocks", "Rows Removed by Filter"):
            if key in node:
                value = node[key]
                if not isfinite(value) or value < 0:
                    raise ValueError("Invalid plan observation.")
                result[key.lower().replace(" ", "_")] = value
        nodes.append(result)
        for child in node.get("Plans", []):
            visit(child)
    visit(root["Plan"])
    return {"planning_ms": root["Planning Time"], "execution_ms": root["Execution Time"], "nodes": nodes}

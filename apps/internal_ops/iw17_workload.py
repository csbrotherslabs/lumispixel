"""Bounded closed-loop workload driver; no Django or network configuration."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from statistics import median
from threading import Event
from time import perf_counter, process_time

from .iw17_performance_metrics import percentile


@dataclass(frozen=True)
class Stage:
    name: str
    workers: int
    rounds: int
    seconds: int = 0


PROFILES = {
    "smoke": (
        Stage("baseline", 1, 2), Stage("sustained", 4, 1),
        Stage("peak", 8, 1), Stage("saturation_probe", 12, 1),
        Stage("recovery", 2, 2), Stage("endurance_smoke", 4, 3),
    ),
    # After a saturation stop, qualify a lower observed load without
    # repeating the ramp. Same mix, budgets, guard and isolated population.
    "qualification": (
        Stage("qualification", 2, 10),
        Stage("endurance_qualification", 2, 500, 120),
    ),
    "extended": (
        Stage("baseline", 1, 500, 30), Stage("sustained", 8, 500, 120),
        Stage("peak", 16, 500, 60), Stage("saturation_probe", 32, 500, 30),
        Stage("recovery", 2, 500, 30), Stage("endurance", 8, 500, 900),
    ),
}


# Repeat the exact smoke ramp with opt-in server/client phase instrumentation.
PROFILES["attribution"] = PROFILES["smoke"]
# Explicit isolated Linux multiprocess profile. Each fixed stage has at
# least 20 observations even for budgeted routes appearing once per pass.
PROFILES["iw18_multiprocess"] = (
    Stage("baseline", 1, 20), Stage("two_users", 2, 10),
    Stage("four_users", 4, 5), Stage("eight_users", 8, 3),
    Stage("twelve_users", 12, 2), Stage("endurance", 12, 500, 120),
    Stage("recovery", 2, 10),
)


@dataclass(frozen=True)
class Operation:
    role: str
    scenario: str
    expected: int
    budget_ms: int | None = None


def workload(admin):
    """Every B route, plus scoped support traffic and explicit denials.

    Repeated known expensive/common reads weight the synthetic mix; not
    actual traffic distribution. Rotation spreads starting routes across users.
    """
    operations = [Operation("admin", name, 200, budget) for name, budget in admin]
    if len({op.scenario for op in operations}) != len(operations):
        raise ValueError("Duplicate admin scenario.")
    by_name = {op.scenario: op for op in operations}
    operations += [by_name[name] for name in
                   ("command_center", "ai_overview", "email_operations",
                    "employee_directory", "approvals", "reporting")]
    operations += [Operation("support", name, 200) for name in
                   ("customer_directory", "support_directory") for _ in range(3)]
    operations += [Operation("support", name, 403) for name in
                   ("automation_center", "billing_overview", "growth")]
    return tuple(operations)


def available_slots(snapshot):
    return (snapshot["cluster_max_connections"] - snapshot["superuser_reserved_connections"]
            - snapshot["reserved_connections"] - snapshot["cluster_client_backends"])


def permitted(workers, snapshot):
    # Conservative one DB backend per outstanding HTTP request, with four
    # additional ordinary slots kept free. This is not a connection-pool model.
    return available_slots(snapshot) >= workers + 4


def connection_timing_summary(samples):
    """Report successful TCP setup observations; full operation timing is unchanged."""
    if not samples:
        return {"samples": 0}
    return {"samples": len(samples), "p50_ms": median(samples),
            "p95_ms": percentile(samples, .95), "p99_ms": percentile(samples, .99),
            "max_ms": max(samples)}


def stage_summary(samples, elapsed):
    groups = defaultdict(list)
    for operation, ms, outcome in samples:
        groups[operation].append((ms, outcome))
    rows = []
    for operation, values in sorted(groups.items(), key=lambda p: (p[0].role, p[0].scenario)):
        timings = [ms for ms, outcome in values if outcome == "ok"]
        row = {"role": operation.role, "scenario": operation.scenario,
               "expected_status": operation.expected, "attempted": len(values),
               "unexpected": len(values) - len(timings), "budget_ms": operation.budget_ms}
        if timings:
            row.update(p50_ms=median(timings), p95_ms=percentile(timings, .95),
                       p99_ms=percentile(timings, .99), max_ms=max(timings))
        # 20+ samples is the same minimum as B; HTTP/concurrent timings are
        # diagnostic, not a replacement for B's serial regression gate.
        row["budget_observation"] = (
            "not_applicable" if operation.budget_ms is None else
            "insufficient_samples" if len(timings) < 20 else
            "exceeded" if row["p95_ms"] > operation.budget_ms else "within")
        rows.append(row)
    successful = sum(outcome == "ok" for _, _, outcome in samples)
    http = [(op, outcome) for op, _, outcome in samples if op.expected != 0]
    accepted_http = sum(outcome == "ok" and op.expected == 200 for op, outcome in http)
    denied_http = sum(outcome == "ok" and op.expected == 403 for op, outcome in http)
    counts = defaultdict(int)
    for _, _, outcome in samples:
        counts[outcome] += 1
    return {"attempted": len(samples), "expected_outcomes": successful,
            "unexpected": len(samples) - successful,
            "expected_outcomes_per_second": successful / max(elapsed, 1e-9),
            "http_attempted": len(http), "http_200": accepted_http,
            "http_expected_403": denied_http,
            "http_expected_outcomes_per_second": (accepted_http + denied_http) / max(elapsed, 1e-9),
            "outcomes": dict(counts), "operations": rows}


def run_stage(stage, operations, request, snapshot, *, worker_cleanup=None):
    """Run bounded concurrent users, fail closed on unexpected outcome or low headroom.

    request(worker, operation) returns a fixed outcome label, never raw data.
    snapshot() runs on the caller/main thread (no extra monitor DB connection).
    """
    if not operations or not 1 <= stage.workers <= 32 or not 1 <= stage.rounds <= 500 or not 0 <= stage.seconds <= 900:
        raise ValueError("Invalid bounded stage.")
    before = snapshot()
    if not permitted(stage.workers, before):
        return {"stage": stage.name, "workers": stage.workers, "state": "insufficient_headroom",
                "before": before}
    stop, start_gate = Event(), Event()
    started = deadline = None

    def worker(index):
        start_gate.wait()
        result = []
        try:
            for offset in range(stage.rounds * len(operations)):
                if stop.is_set() or (deadline is not None and perf_counter() >= deadline):
                    break
                operation = operations[(offset + index * 7) % len(operations)]
                request_start = perf_counter()
                try:
                    outcome = request(index, operation)
                except Exception:
                    # Do not persist URLs, session headers, response body or exception text.
                    outcome = "transport_or_request_error"
                result.append((operation, (perf_counter() - request_start) * 1000, outcome))
                if outcome != "ok":
                    stop.set()
                    break
            return result
        finally:
            if worker_cleanup is not None:
                try:
                    worker_cleanup()
                except Exception:
                    stop.set()
                    raise RuntimeError("Worker cleanup failed") from None

    peak = {key: value for key, value in before.items() if key != "active_wait_categories"}
    minimum_free = available_slots(before)
    snapshots = 1
    headroom_stop = False
    wait_backend_samples = defaultdict(int)
    wait_snapshots = 0
    with ThreadPoolExecutor(max_workers=stage.workers) as pool:
        futures = [pool.submit(worker, i) for i in range(stage.workers)]
        cpu, started = process_time(), perf_counter()
        deadline = started + stage.seconds if stage.seconds else None
        start_gate.set()
        try:
            pending = set(futures)
            while pending:
                _, pending = wait(pending, timeout=.25)
                current = snapshot()
                snapshots += 1
                if "active_wait_categories" in current:
                    wait_snapshots += 1
                    for category, count in current["active_wait_categories"].items():
                        wait_backend_samples[category] += count
                for field in ("test_database_client_backends", "test_database_active_backends",
                              "cluster_client_backends"):
                    peak[field] = max(peak[field], current[field])
                minimum_free = min(minimum_free, available_slots(current))
                if available_slots(current) < 4:
                    headroom_stop = True
                    stop.set()
        finally:
            stop.set()
        samples = [item for future in futures for item in future.result()]
        elapsed = perf_counter() - started
        process_cpu = process_time() - cpu
    after = snapshot()
    summary = stage_summary(samples, elapsed)
    return {"stage": stage.name, "workers": stage.workers, "state": "measured",
            "requested_seconds": stage.seconds, "duration_reached": bool(stage.seconds and elapsed >= stage.seconds),
            "elapsed_seconds": elapsed, "process_cpu_seconds": process_cpu,
            "headroom_stop": headroom_stop, "minimum_sampled_free_slots": minimum_free,
            "connection_samples": snapshots,
            **({"wait_snapshots": wait_snapshots,
                "active_wait_backend_samples": dict(wait_backend_samples)} if wait_snapshots else {}),
            "before": before, "sampled_peak": peak,
            "after": after, **summary}

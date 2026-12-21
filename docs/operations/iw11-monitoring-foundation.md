# IW11 Batch A — Monitoring foundation

Baseline: dev at 0ca22fae229a528ac8d9c05fc0706f8cd85b50f7. Before the change, GET read alerts only, POST executed dependency and business checks inline, and no health observations were stored. Existing alert visibility and actions remain in place. Runtime latency baseline is not measured in this connector environment. Run the same authenticated System GET workload against the base and candidate on isolated PostgreSQL; record query counts, p50/p95, seed size and hardware. The new focused test records a query budget (20 provisional), not a measured production latency. The CI step uses the same synthetic benchmark module on the pinned IW10 base and candidate, with 0 and 1000 alerts, 3 warmups and 20 measured GET requests per size. The logs contain p50/p95 and min/max query counts; this is an isolated single-client baseline, not a production or enterprise-scale benchmark. Enterprise-scale acceptance remains IW11.17.

## Contracts and operation

The versioned registry covers the three existing dependency checks only. Other components, external availability, capacity, incident recovery and historical rollups are later batches. The checks prove connectivity only. Local storage is not a B2 success. Missing, stale and disabled evidence are not healthy. Health observations store only fixed reason codes, measured elapsed milliseconds, time and contract version. Latest state is a pointer to one observation per dependency. No historical backfill.

Manual POST stores a coalesced request and audit event in PostgreSQL; no broker operation happens in HTTP. Beat dispatches every 30 seconds, even when periodic probes are disabled, to drain manual requests. Requests expire after 10 minutes. Scheduled collection is opt-in via IW11_MONITORING_ENABLED; IW11_MONITOR_INTERVAL_SECONDS defaults to 60 (30–120), B2 is checked every 300 seconds. Lease is 90 seconds; Celery soft/hard limits 35/45 seconds; one global lease serializes execution and publication. A crashed run is marked failed on next dispatch/claim; a stale publisher is fenced. No immediate retry: a subsequent scheduled slot is the bounded retry. The database query has a statement timeout, Redis and B2 have short socket timeouts, B2 disables SDK retries. Connection acquisition, DNS and CLI execution cannot be guaranteed by these limits alone; use a supervised process timeout for the CLI. External outage detection is IW11.8.

Run the legacy CLI from a trusted operator shell:
    python manage.py run_internal_monitoring

Manual/CLI runs retain existing support, email configuration and automation reconciliation. Scheduled runs only collect infrastructure health; the legacy automation and support workflows are not replaced. Existing immediate alert/recovery semantics are intentionally preserved until IW11.10. New observation publication and alert updates are fenced. A legacy synchronization failure is recorded as partial without discarding accepted evidence. The monitoring database itself remains a dependency; no evidence is fabricated during database outages.

Retention defaults to 30 days (7–90 configurable). Hourly scheduled cleanup when enabled removes up to 1000 expired non-current observations and 1000 terminal execution rows with no remaining observations; the current evidence pointer and active lease are protected. Operators can also run:
    python manage.py prune_system_monitoring

Retention must be revisited before incident evidence links and rollups are introduced. Rollout: apply migration 0026, restart web/worker/Beat with matching code, verify manual collection, then enable periodic probes in the intended environment only. Do not enable in production from this PR.

## Focused acceptance

    python manage.py makemigrations --check --dry-run
    python manage.py test apps.internal_ops.tests_system_monitoring apps.internal_ops.test_iw11_monitoring_foundation --verbosity 2

Run PostgreSQL transaction and browser acceptance through CI; no local PostgreSQL requirement. No live external services are required for the focused tests. The focused suite also exercises simultaneous lease claims using independent PostgreSQL connections; a full multi-process, infrastructure failure and enterprise scale benchmark remains required. The CI step explicitly rejects skips in this focused suite.

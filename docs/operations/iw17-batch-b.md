# IW17 Batch B — Enterprise performance and database scalability

2026-12-18. Owner reported Batch A focused results (46/46, 69/69, no migration
drift) and explicitly requested B. See [Batch A](iw17-batch-a.md). Verified
dev `597c5a004863c7c5b145f2a07c244c3d92b4cec7`, existing feature parent
`1063ce2f66ab7278938150087a827e11852a8f38`, no open IW17 PR.
Continue `feature/iw17-enterprise-security-performance-validation`. No
discretionary CI, PR, merge, production deploy, schema or configuration
activation. No new runtime dependency, index, cache, monitoring engine or
business logic. Preserve all existing access, accounting, consistency and
performance thresholds. Performance correction requires actual evidence.

## B.1–B.10 implementation and evidence map

| Subtask | Implemented / reused | Pending measurements |
| --- | --- | --- |
| B.1 Instrumentation | Opt-in, privacy-minimized Django execute wrapper, wall time, process CPU, query execution time/count, quantiles; no SQL/params retained. Six discoverable pure tests. | Actual candidate timings |
| B.2 Route inventory | 26 authenticated admin read scenarios cover all 15 registered navigation destinations plus important directories, priorities, governance, email, financial and report-library reads; two support scenarios. | Measured status, headers, latency, growth |
| B.3 Command Center and customer intelligence | Reuse IW3 fixture, real synthetic stock observation and customer-command refresh; enforce existing overview and integrated query/timing budgets. | Scale/pagination results |
| B.4 People and support | 10/100 synthetic employee records, 100/1000 mixed support tickets; actual allowed role requests and bounded pages. | Query growth and high-latency paths |
| B.5 Financial/resource operations | Same isolated workspace/plan/AI allowance/gallery fixture used by IW3; owner-consistent queued AI jobs; financial and infrastructure views; subscription pagination. | Broader transaction/ledger history uses IW9/IW10 existing tests; no duplicated financial records or invented settlement |
| B.6 Automation / health | 100/1000 local job histories, email attempts and system alerts; default authenticated reads; reuse IW11/IW12 deep history/scale gates. | Worker throughput, real broker/cache and concurrent capacity belong in C/D |
| B.7 Trust / Growth / Reporting | Security case register, Growth overview and report-library admission metadata; existing IW13 domain guards and IW14/IW15 scale budgets remain mandatory. | Existing large event/snapshot/artifact histories and role scopes reviewed in dedicated gates |
| B.8 Query plans and pagination | Three representative bounded SELECT plans (support, approval, audit) with sanitized EXPLAIN ANALYZE/BUFFERS, five real cursor journeys with bounded non-overlap. | Actual plan node/index/buffer evidence; not exact full-view SQL |
| B.9 Connections / compute / cache | Test DB aggregate pg_stat_activity snapshots, cluster limits, process CPU, separate Python allocation tracing, warm/first-observed contrast; cache backend label and plan buffer hits/reads. | Actual server CPU/RSS, pool wait/connection peak, real cache effectiveness and cold-cache runs under separate isolated infrastructure in C |
| B.10 Baseline / regressions | Preserve prior budgets; output consistent JSON lines, old domain gates remain intact, pure measurement tests discovered by full CI. | No runtime optimization without measured bottleneck; collect evidence and correct demonstrated issues before acceptance |

## Measurement procedure and limitations

New explicit dotted test `apps.internal_ops.iw17_performance_acceptance` requires
the existing assert_test_database guard, PostgreSQL loopback test database,
and config.settings_test. It fails on SQLite rather than generating misleading
PostgreSQL evidence. All seed data synthetic, inserted directly in disposable
test transactions; no real provider/broker/scheduler/worker/production data.
Population is 100 then 1000 photographer workspaces, gallery/AI quota/subscription
fixtures, matching ticket, approval, automation and email attempts, alerts,
security incidents, audit fixture and report-request metadata; 10 then 100
ordinary employee records plus support actor. A real queued AI job matches
gallery ownership; these fixtures do not run jobs or imply financial settlement.
Customer stock is set from known seeded population and the customer-command
snapshot is refreshed outside measurement. Normal authorized GET audit effects
are retained; audit rows increase during samples. Existing domain-specific
benchmarks provide deeper datasets (IW16 50k tickets/approvals, IW11 observation
history, IW14 million events, IW15 report artifact/history population). Do not
infer production capacity from this moderate cross-domain baseline.

For each population, 26 admin and 2 support scenarios; two preliminary requests
(including recorded first-observed value), 20 warm samples, separate allocation
diagnostic. 1,120 planned timed warm requests total, plus warmups, diagnostics,
page journeys, and three denied privileged destinations per population.
Query wrappers preserve execute return/arguments/errors. Count is execute/
executemany calls on the default connection, not row count or complete external
provider work. SQL time is execute-call duration (not all fetch/materialization
or DB server CPU). Process CPU is application Python process total, not host CPU.
Python peak allocation bytes are measured using tracemalloc on an extra request,
not included in latency, not process RSS or native memory. Cache backend is
reported, but first-observed is not cold cache (seeding and earlier operations
may warm DB/templates); no flushing or manipulating shared caches. Plan
shared-buffer hit/read values are scoped to representative SELECTs, not an
application cache hit ratio. Do not treat sampled test DB sessions as peak
connection consumption or the cluster limit as available production capacity.

Evidence lines:
- IW17_ENV: runtime/cache/backend provenance, sample count and measurement mode.
- IW17_READ: population, role, operation, first observed/warm p50/p95/p99/max
  wall, process CPU and SQL timings, max/query growth, separate allocation peak.
- IW17_PAGE: first/second count and metrics, no overlap or cursor disclosure.
- IW17_PLAN: only allowlisted node types/index names/row/time/loop/buffer counters;
  no SQL predicates, query text, connection info or customer data.
- IW17_CONNECTIONS: before/after snapshots of only aggregate current test DB
  client and active backends, PG version and cluster configured reservations.
P50 median, p95/p99 nearest rank. Twenty samples means p99=max; do not infer a
stable tail or throughput, use longer mixed concurrency runs in C.

## Preserved gates

| Existing contract | Bound |
| --- | --- |
| Command Center overview | p95 <=400ms, <=15 calls |
| Priorities | p95 <=500ms, <=30 calls |
| Governance | p95 <=500ms, <=15 calls |
| Customer directory | <=15 calls |
| Growth overview | p95 <=400ms, <=15 calls |
| Reporting overview / library | p95 <=500ms / <=350ms |
| IW16 integrated, IW14 growth, IW15 reports | <=2 additional max calls at larger scale |
| Selected fixed page projections | nonempty and <=50 rows (IW13 register <=30, reports <=20) |
| Five cursor journeys | 50 first rows, <=50 next, nonempty, no overlap |
| Capability gates | unauthorized role gets 403, all successful internal reads no-store |

Other endpoint resource/timing metrics are diagnostic, not invented new passing
thresholds. Existing exact domain tests and their accepted query/time budgets
remain mandatory. Run rules unchanged; no CI edits or discretionary trigger.
Use findings to identify bottlenecks, then compare like-for-like candidate data
before/after. Do not tune SQL, raise budgets, add indexes or pooled connections
speculatively. A failing existing budget is a blocker needing evidence-driven
correction, not a reason to disable the assertion.

## Actual validation and owner acceptance commands

Source review of actual internal route registries, existing scale gates,
fixtures/model constraints, pagination and database connection audit.
Python compilation passed for three new modules. Six pure helper tests passed
locally in 0.001s, with actual helper module and no Django stubs needed.
Independent AST check verified 15/15 navigation destinations, 26 unique admin
scenario labels, and all referenced route names exist. No full checkout or
Django installed in scratch: no PostgreSQL measurements, actual query plans,
database migration check on this candidate, or performance improvement claim.
Batch A passed locally per owner; dependency and staging findings remain open.

Run locally from exact feature checkout, with existing isolated PostgreSQL
test credentials. Do not use production DB or enable real external providers.

```
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_performance_metrics apps.internal_ops.test_iw3_performance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw17_performance_acceptance --settings=config.settings_test --noinput
```

Save sanitized IW17_* output and exact test summary. For a failing subtest,
provide scenario, scale, threshold and metrics; no raw SQL or environment
credentials. Explicit dotted benchmark intentionally not named test_*;
normal full CI discovers the six pure tests. Batch G must run explicit
IW17 performance acceptance and all existing mandatory suites on exact
candidate, including IW11, IW14, IW15 and IW16 scale suites. If running prior
scale suites locally, use their exact dotted labels on PostgreSQL; their
existing budgets and fixtures are unchanged. No mandatory tests skipped.

## Capacity handoff

Existing database audit reported 25 connections including three reserved,
not a current live limit. The new read snapshot records actual local test
cluster settings only. Batch C must verify isolation, direct/pool connection
budget, provider reservations, separate worker and load-generator resources,
Gunicorn process/thread and Celery concurrency, restart overlap, saturation and
queue wait; collect server CPU, resident memory, database/Redis metrics,
cold/warm cache, throughput and tail latency. Preserve approved thresholds
and use no production credentials. RPO/RTO and provider failover remain D/E/IW18
obligations. Owner review of measured B results required before C.

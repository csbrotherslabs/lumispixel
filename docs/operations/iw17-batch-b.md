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


## Owner local acceptance and benchmark review (2026-12-18)

Owner reported focused regression **13/13 passed (2.267s)** and supplied the
complete `iw17-performance.log`. Independently parsed the submitted log:
explicit PostgreSQL test **1/1 passed (56.839s)**, 56 unique role/scenario/scale
measurement rows, 1,120 warm timed requests, six plan summaries, five
successful nonoverlapping cursor journeys (50/50 rows for each), four
connection snapshots. All 12 p95 and 10 absolute query-budget comparisons
passed, zero query growth for all 28 scenarios at 10x population including
the required +2 comparisons. Expected 403 warnings on automation, billing,
growth for support actor at each scale were intentional policy checks, not
test failures. Reported environment Windows, Python 3.12.7, PostgreSQL
server_version_num 190000, LocMemCache, 20 warm observations per scenario.
Local exact git SHA not included in evidence; feature head verified as
`a27e99674d9a769c21c9cb22e47d3d738e81f4cd` when reviewing. This is analysis
of owner-provided measurements, not independently executed validation or
exact-candidate CI certification. Retain sanitized aggregates only.

### Measured baseline

| Role / scenario | 100 p95 ms | 1000 p95 ms | 100 max queries | 1000 max queries | 1000 SQL execute p95 ms | 1000 p99 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| admin / command_center | 86.22 | 68.03 | 11 | 11 | 22.60 | 70.30 |
| admin / priorities | 58.56 | 67.37 | 16 | 16 | 24.23 | 83.86 |
| admin / governance | 19.16 | 21.20 | 6 | 6 | 7.12 | 28.02 |
| admin / customer_command | 18.88 | 29.52 | 6 | 6 | 8.53 | 29.88 |
| admin / customer_directory | 45.87 | 46.89 | 9 | 9 | 21.03 | 67.39 |
| admin / photographer_directory | 44.00 | 45.78 | 9 | 9 | 16.89 | 51.43 |
| admin / employee_command | 38.88 | 56.39 | 12 | 12 | 26.75 | 58.89 |
| admin / employee_directory | 66.37 | 93.50 | 8 | 8 | 56.31 | 93.84 |
| admin / support_command | 46.67 | 46.94 | 12 | 12 | 22.40 | 55.45 |
| admin / support_directory | 38.78 | 44.66 | 7 | 7 | 18.16 | 45.70 |
| admin / ai_overview | 67.19 | 114.00 | 12 | 12 | 68.64 | 130.39 |
| admin / storage_overview | 81.12 | 76.19 | 13 | 13 | 21.87 | 103.12 |
| admin / infrastructure | 17.24 | 15.73 | 6 | 6 | 5.23 | 22.10 |
| admin / billing_overview | 62.12 | 57.67 | 14 | 14 | 32.10 | 64.48 |
| admin / subscription_directory | 46.94 | 56.44 | 9 | 9 | 26.34 | 62.44 |
| admin / photographer_finance | 42.59 | 41.12 | 13 | 13 | 16.24 | 173.34 |
| admin / system_health | 18.93 | 28.49 | 8 | 8 | 10.23 | 32.33 |
| admin / automation_center | 51.48 | 42.85 | 25 | 25 | 17.31 | 46.60 |
| admin / email_operations | 57.01 | 90.27 | 11 | 11 | 44.18 | 104.64 |
| admin / trust_safety | 23.15 | 24.49 | 9 | 9 | 9.89 | 24.82 |
| admin / security_register | 30.35 | 32.97 | 9 | 9 | 11.49 | 36.75 |
| admin / growth | 37.84 | 42.56 | 9 | 9 | 15.32 | 70.40 |
| admin / reporting | 88.67 | 105.55 | 21 | 21 | 39.58 | 124.54 |
| admin / report_library | 67.94 | 55.68 | 9 | 9 | 19.75 | 89.97 |
| admin / approvals | 47.82 | 39.16 | 7 | 7 | 13.85 | 39.72 |
| admin / audit | 48.47 | 63.69 | 8 | 8 | 27.97 | 67.85 |
| support / customer_directory | 57.54 | 33.67 | 9 | 9 | 14.34 | 44.59 |
| support / support_directory | 34.81 | 38.66 | 7 | 7 | 15.12 | 40.87 |

At 1000 population, largest p95 114.00ms (AI overview); largest warm p99
173.34ms (photographer finance, with 20 samples p99 is max).
Median of scenario p95s 46.81ms at 100 and 46.34ms at 1000 (not a pooled
latency quantile). Maximum scenario Python allocation diagnostic ~859 KiB
(Command Center); not RSS or host memory. Each connection snapshot observed
one test-database backend, cluster max 100, three superuser-reserved and zero
additional reserved; no concurrent capacity claim or production connection
budget. At larger scale, representative plan execution 0.061ms open support
(index support_created_keyset_idx), 0.034ms pending approvals
(iw3_approval_recent_idx), 0.026ms recent audit (iw3_audit_recent_idx);
all shared-buffer reads zero (warm hits only), no temp reads/writes. Small
support population planner correctly chose a sequential scan/sort; observed
0.051ms. No index addition warranted by this evidence.

### Findings carried to C/F

- AI overview p95 67.19 -> 114.00ms, SQL execute p95 30.5 -> 68.64ms,
  unchanged 12 calls. Email operations 57.01 -> 90.27ms; employee directory
  66.37 -> 93.50ms with SQL execute p95 56.31ms at larger scale. Prioritize
  these routes in mixed workload and compare actual plans under concurrency.
  No breached approved budget observed; root cause not established.
- Approval second-page one-off 166.13ms vs first 30.21ms, seven queries both,
  second SQL execute 13.86ms. Employee second-page 78.81ms vs first 37.09ms,
  eight queries both. Do not infer a repeatable slowdown from single samples;
  include repeated cursor journeys in C. Photographer finance tail 173.34ms
  is a single maximum at 20 samples.
- All five cursor tests passed 50+50 unique records and retained query counts.
  No query count growth is not proof of bounded DB scanning or stable latency.
  All 56 warm scenario measurements are single-threaded, process-local and
  moderate synthetic scale; no browser/network, worker throughput, cold
  cache, production data, independently verified database/pool limits or
  real provider latency. Existing larger-domain tests still required at G.

Decision: **Batch B local acceptance supported; no evidence-driven runtime
remediation required now. Recommend C after owner approval.** Keep dependency
and staging security checks, real capacity, recovery and operational monitoring
open. No discretionary CI, no merge, no production activation.

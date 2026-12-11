# IW3 — Internal Workspace performance modernization

Status: IW3 development acceptance approved with two p95 exceptions on 2026-12-11. Owner authorized PR #1187 merge into dev and a separate IW4 branch; no production deployment, live migration or connection-policy change authorized. IW2 local acceptance was 493 tests across six gates; retain those contracts.

## Baseline and measurement (IW3.1)
Pinned post-IW2 baseline: 3509ea91bd79b1dece4a766ee494a89e52d574e7. Historical IW1 fetch mean was 908.3 ms across 13 pages × 6 samples; server profiling on three pages attributed ~95% of measured app time to SQL execution and DB connection establishment. These are historical measurements, not the current baseline. No post-IW2 measurements were collected before implementation because the owner deferred local runs and the connector cannot execute the application's local runtime. Preserve the pinned commit and capture a matched baseline in a separate detached worktree or disposable copy before claiming any improvement.

Use the existing IP1 diagnostic profile and safety gates, with an explicitly approved synthetic data target, no production database, no live mail/broker, loopback server only. See IP1_INTERNAL_BASELINE.md and IP2_SHARED_OPTIMIZATION.md for exact environment pin and safe media checks. Both baseline and candidate must use the same synthetic data, identity, machine, workload, and network, with the intended connection-policy difference recorded. Do not copy private production records or credentials to benchmark artifacts. Apply candidate migrations only to its disposable database clone. Ordinary Django test DB timing is not a substitute for networked WSGI measurements.

New tools:
- scripts/iw3_browser_probe.py: 13 list routes, at least 31 sample rounds; manual synthetic admin login in a local Chromium context, no stored credentials/session/HTML, loopback-only network. Emits navigation timing and observed LCP, optionally extracts the matching sanitized server event cohort after login. No INP or full browser field-vitals certification.
- scripts/iw3_profile_report.py: compares sanitized IP1 app timing JSONL, equal per-route sample counts and consistent reported target; discards first route sample, requires at least 30 warm observations for p95. Reports mean, median, p95, max queries, median SQL and connection times. Target identity/data equivalence still requires operator verification. Checks overall equal-route-weight mean reduction >=50%, standard p95 <=400ms / complex <=800ms, and 15/25 query ceilings. The 454ms historical mean target is indicative only; do not confuse historical fetch latency with app timing.

In each isolated baseline/candidate worktree, launch the already documented IP1 server at 127.0.0.1:8765, single-threaded/no reload for the connection experiment. Use the current probe script (copy just the two scripts to a neutral working directory for baseline if needed):
 
    python scripts/iw3_browser_probe.py --output iw3-baseline-browser.json --server-log iw3-baseline-server.log --server-output iw3-baseline.jsonl

Repeat on candidate with candidate filenames. Log path must be the actual server stderr output path; use a fresh UTF-8 log and no concurrent traffic. Sign in to the synthetic admin account manually. The collector starts at the current file offset after login and rejects mismatched counts.

    python scripts/iw3_profile_report.py iw3-baseline.jsonl iw3-candidate.jsonl --require-targets

For production-like synchronous WSGI topology, separately validate worker/thread pool limits and capacity. A local runserver experiment does not validate deployed concurrency, network or B2. Browser LCP is reported but no automated INP/CLS gate is implemented here.

## Implementation mapping

| Milestone | Candidate implementation |
|---|---|
| IW3.1 | Pinned comparison protocol, sanitized browser collector and server report; sequential remote comparison completed; see final acceptance below |
| IW3.2 | Bounded opt-in transaction-pool client connection reuse; default unchanged |
| IW3.3 | Internal shell bypasses unused marketing catalog and studio navigation; public employee relation joins role and department; permission and unread visibility remain current |
| IW3.4 | Customer list/detail joins one-to-one profiles/subscription/plan; customer and employee counts consolidated; gallery count/sum combined; bounded pages |
| IW3.5 | Batch subscription, current AI usage, consistent gallery storage and plan allowance reads; AI/billing counts consolidated; storage totals and gallery list quarantine inconsistent ownership |
| IW3.6 | Automation and financial aggregates consolidated; email attempt evidence counts consolidated; business reconciliation window counts/sample in one query per type; latest three attempts on list, paginated full detail; defer unused email body/payload reads |
| IW3.7 | Scoped approval/audit/system counts consolidated; audit list/export/timeline projections omit raw reason/summary/metadata DB payload; dashboard activity uses indexable UTC/local-day range; support list excludes unused description |
| IW3.8 | Signed filter/path-bound count-free forward keyset paging for customer/employee/resource/approval/audit/system/attempt history tables; ten explicit indexes across six apps |
| IW3.9 | No global caching of authorization, audit records, billing, or customer metrics. Reuse scoped query definitions and aggregate in one DB statement; heartbeat uses one cache get_many call. Existing request-local unread cache and no-store headers retained |
| IW3.10 | Synthetic fixtures, selector query-count and pagination tests, local PG growth gate at moderate or optional full enterprise-scale cohort |

## Design and release conditions

Connection reuse: DB_POOL_CLIENT_CONN_MAX_AGE is explicitly bounded 0–60 seconds (default 0). Only used for PostgreSQL transaction pooling. Existing health checks, disabled server-side cursors and disabled server prepared statements preserved. Do not enable on ASGI, unverified thread/pool capacity, or production until the benchmark and infrastructure checks pass. IP1 diagnostic LUMISPIXEL_IP1_POOL_CONN_MAX_AGE remains the existing isolated override. No production setting changed.

Pagination: 50 rows by default, stable unique final PK tie-breaker, signed tokens bound to route/path/filter state. First/next navigation and browser history; no arbitrary deep offset on newly paginated views. Current authorization reapplied each request. Employees now ordered by record PK for stable traversal; storage workspace list ranked within the current workspace-ID page, not globally. Largest galleries remain globally ordered. Ticket, automation and email list pages retain their existing 50-row Django paginator, bounded but still offset/count based. Support timing and organization-wide aggregates can still scan large data; full text substring search can still scan, and no claim of database CPU or latency being constant. Pending approvals and support failure panels remain bounded previews; their complete records are accessible via existing appropriate routes where present. Cross-request caching intentionally not introduced for sensitive/live aggregates.

Indexes: model migrations accounts 0015, ai_engine 0003, billing 0007, galleries 0043, notifications 0012, internal_ops 0010. Standard AddIndex migrations; review lock duration, space, EXPLAIN plans, backup and production deployment sequence before applying to live tables. No production migration executed. Database schema check means no **unrepresented** model changes after committed migrations, not no migrations needed.

Test fixtures are restricted to config.settings_test and local test-prefixed PostgreSQL (in-memory SQLite for ordinary focused unit tests). The explicit scale gate requires PostgreSQL. Moderate cohort: 10,000 customer profiles including 1,000 photographer workspaces, 10,000 audit rows. Full cohort: 100,000 customers including 10,000 workspaces and 1,000,000 audit events. Synthetic rows only; bulk insert in bounded batches. Tests verify query growth and page cardinality on customers, AI, storage, billing, audit. Not representative of actual production event distribution, email volume, or concurrent workloads; no latency assertion from local test-client elapsed time. Full-scale remains opt-in because of disk/time. IW16/IW17 broader load/concurrency remains pending.

## Consolidated IW3.11 acceptance (run locally after pulling)

From activated Windows venv at repository root:

    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\iw3_acceptance.ps1

Optional full scale (may use considerable local database space):

    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\iw3_acceptance.ps1 -FullScale

Optional matched latency evidence as part of the same runner:

    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\iw3_acceptance.ps1 -FullScale -BaselineLog iw3-baseline.jsonl -CandidateLog iw3-candidate.jsonl

Runner executes internal, shared, domain, PostgreSQL concurrency, browser, worker, scale and schema gates separately inside one invocation. Saves stdout/stderr and summary.json in ignored iw3-acceptance-* directory. Explicit concurrency/browser/worker/scale may not skip. Latency gate is explicitly null/not run if logs are absent; green automated suites alone do not establish latency success. The domain suite extends IW2 tests to billing/AI/financial automation and storage. No exact overall test count asserted until discovery/runtime. Report complete failure logs if any; no partial result misrepresented as accepted.

## IW3.11 — final development acceptance (2026-12-11)

Owner-reported local acceptance: internal 194, shared 310, domain 52, concurrency 1, browser 1, worker 1, scale 1 (560 tests passed); schema check passed. Eight pre-latency gates passed. Moderate local PostgreSQL scale fixture: 10,000 customers (1,000 photographer workspaces), 10,000 audit events. Runtime tests executed by owner, not connector.

Owner supplied `iw3-latency-report.json` for candidate `e563ba9f75fc312f700d06c87c800ae4c89111a8` against pinned post-IW2 baseline. Revised protocol: same disposable remote PostgreSQL database sequentially, baseline measured before candidate index migrations, local media, synthetic administrator, normal Django form login, authenticated HTTP-only loopback requests, single-threaded diagnostic server, transaction pool, connection max age 0 vs 60 seconds, health checks enabled. 31 samples per route per version, first discarded: 806 requests, 780 warm observations. Synthetic cohort 10,000 customers, 1,000 workspaces, 10,000 seed audit events; login may add normal audit rows, so not byte-identical data. No browser LCP/INP or deployed throughput measurement. Original browser/clone protocol superseded for this development acceptance only. Raw report and timing evidence retained by owner locally; aggregate evidence below.

| Route | Baseline mean ms | Candidate mean ms | Baseline p95 ms | Candidate p95 ms | Max queries before → after | p95 target ms |
|---|---:|---:|---:|---:|---:|---:|
| Dashboard | 621.89 | 379.84 | 750.52 | 423.30 | 9 → 9 | 400 |
| Customers | 8409.45 | 311.97 | 9126.72 | 364.51 | 215 → 6 | 400 |
| Employees | 967.02 | 332.43 | 1113.10 | 371.68 | 17 → 7 | 400 |
| Tickets | 829.84 | 314.72 | 1034.26 | 335.53 | 14 → 7 | 400 |
| AI operations | 9367.36 | 474.71 | 10961.52 | 489.50 | 244 → 11 | 800 |
| Storage operations | 12582.38 | 452.90 | 13335.62 | 528.20 | 314 → 10 | 800 |
| Billing operations | 1174.87 | 503.22 | 1227.31 | 801.29 | 20 → 11 | 800 |
| Automation center | 1115.21 | 476.63 | 1304.82 | 489.07 | 23 → 11 | 800 |
| Email exceptions | 695.74 | 231.98 | 722.15 | 263.60 | 12 → 5 | 400 |
| Email operations | 1096.32 | 560.66 | 1140.46 | 616.49 | 22 → 13 | 800 |
| Approvals | 834.37 | 264.80 | 904.33 | 272.99 | 15 → 6 | 400 |
| Audit | 934.74 | 279.22 | 1031.52 | 289.27 | 15 → 6 | 400 |
| System | 858.29 | 266.37 | 930.70 | 284.94 | 16 → 6 | 400 |

Equal-route-weight mean 3037.50 → 373.03 ms (87.72% reduction, target >=50% passed). All 13 query ceilings passed; sum of route maxima 936 → 108 (88.46% reduction; not a traffic-weighted workload metric). Candidate median connection establishment time 0 ms for all routes, not every request. Eleven of 13 p95 targets passed. Dashboard exceeds 400 ms by 23.30 ms; billing exceeds 800 ms by 1.29 ms. Strict report `targets_met: false` remains unchanged. Owner explicitly accepted these exceptions for dev merge, not a full strict pass. Revisit both routes in milestone performance acceptance.

## Outstanding production release conditions

Development acceptance only. Preserve IW2 open release conditions. No production data or settings changed by this work. Keep `DB_POOL_CLIENT_CONN_MAX_AGE=0` in production until targeted WSGI worker/thread and pool capacity, reconnection/failure behavior, concurrent workloads and infrastructure checks are validated and release approval is obtained. Review live index migration locks, space, backup and deployment sequence. Full-scale optional fixture, deployed storage/provider/broker behavior, real browser field performance, and production load remain unverified. Do not deploy or run production migrations without separate approval. No new automated test run claimed for this documentation-only update.

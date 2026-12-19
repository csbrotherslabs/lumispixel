# IW17 Batch F — Enterprise hardening and remediation

2026-12-18. Owner approved Batch E (85 passing owner-local executions) and
F on the same `feature/iw17-enterprise-security-performance-validation` branch.
Verified entry SHA `6aed68f1dd7a1bcfe750e889d1ab5924a78f525a`, dev
`597c5a004863c7c5b145f2a07c244c3d92b4cec7`; no open IW17 PR.
Consolidated scope below. Discretionary CI frozen, no merge, production
activation, real provider traffic, queue processing or schema changes authorized.

## F.1–F.10 consolidated scope and current disposition

| Item | Work and disposition |
| --- | --- |
| F.1 Evidence reconciliation | Read approved A–E records; distinguish test-code completion, owner-reported acceptance and actual staging/provider evidence. Verified branch/PR. |
| F.2 Security remediation review | A corrected a confirmed privileged-account entry gap; E fixed the collector exception collision. No new authorization changes without evidence. Preserve all capability, fresh actor, tenant, CSRF, report ownership, financial and signed-media gates. Dependency/advisory and live edge validation remain open. |
| F.3 Performance attribution | Implement opt-in paired phase measurement for the exact prior smoke ramp; isolate TCP, HTTP headers/body, application wall/thread CPU, SQL execution, actual DB connect, query count and bytes; sample coarse database wait categories. Local measurement required. |
| F.4 Command Center bottleneck | Retain 400ms budget and required access audit. Review source and actual measured phases; do not remove audit, narrow metric visibility or cache authorization. Runtime correction conditional on evidence. |
| F.5 Reporting bottleneck | Retain 500ms budget, current report/source authorization and privacy/lineage. Source shows deliberately repeated fresh authorization at preview boundaries; do not collapse those checks speculatively. Runtime correction conditional on evidence. |
| F.6 Scalability/connection hardening | Actual wait-category sampling plus existing free-slot guard, exact sample coverage, bounded spool/queue/connection evidence. No speculative index/pool/concurrency or DB configuration changes. |
| F.7 Recovery/observability remediation review | D synthetic dump/restore and E signed ingress/lost-ack regression reviewed. Test-only timing exposes no SQL, payloads, session IDs or credentials; guarded loopback only. Independent actual recovery, alert/dead-man and provider evidence remain staging obligations. |
| F.8 Regression and evidence disposition | Add fixed-format timing protocol, paired sample tail summary, explicit capacity disposition distinguishing failure/breach/incomplete/within-observed-budgets. No weakened thresholds, checks or skips. |
| F.9 Dependency/configuration/release risk review | Existing A dependency review protocol retained. Owner to supply pip check and actual advisory evidence, or documented blocker. No auto-upgrades or fabricated clean scan. |
| F.10 Acceptance/handover | Persistent risk ledger, focused tests, exact candidate evidence and decision below. Remediation remains open until F.3 evidence identifies whether runtime or harness correction is warranted; G not authorized here. |

## Evidence carried from C

The original numeric IPv4 corrected workload reached 12 users with all 504
attempts attaining expected outcomes, 13 sampled cluster clients, minimum
84 free ordinary slots, TCP connect p95 43.60ms. Command Center 24 samples
p95 1731.68ms (400ms budget); Reporting 24 samples p95 1187.85ms (500ms).
Process CPU 24.797s / 23.392s elapsed, but combined load generator/WSGI/DB
client contention is not measured host CPU utilization. Two-user qualification
and 120-second short endurance both met all six sample-sufficient budgets.
Serial Batch B 1000-row p95 68.03/105.55ms for Command/Reporting is context,
not comparable end-to-end HTTP. No evidence for changing indexes, dropping
audit or authorization queries, enabling shared caching or increasing
connection limits. Rendering, database connection negotiation, execute/fetch,
lock waits, WSGI scheduling and CPU contention have not been separated.

## Attribution architecture

`IW17_CAPACITY_PROFILE=attribution` repeats the unchanged smoke stages,
roles, weights, 1000 workspaces, transport, budgets and stop/recovery logic.
It installs an outermost test-only middleware **only** within the explicit
LiveServer test settings; instrumentation active only with the opt-in profile
and dedicated test settings + disposable loopback DB + numeric loopback client.
No production middleware or settings change. The response timing header is
fixed numeric data on isolated test responses only. Reject missing/malformed
header; require one paired timing observation per successful expected HTTP
outcome (including intended 403), no service admission timing in the HTTP
attribution rows. Report body size, not contents.

- Application wall includes the downstream middleware/view/template path
  until response object returned. Thread CPU is not process or host utilization
  and clock granularity can vary. SQL execute wall excludes fetch and
  processing outside execute; actual DB connect wall includes initialization.
  Connect and SQL timings may overlap, so **never add their percentiles or
  subtract them to infer a residual**. Client total spans TCP through complete
  bounded body read, measured separately from unchanged overall operation
  wall in the workload driver. Header wait after connect and body-read timing
  are not pure network or queue delay; server and client share a host.
- Record per-scenario phase p50/p95/max and medians for the slowest 5% of
  **same-request** client total samples (tail count included). Do not compare
  arbitrary independent quantiles as if from identical requests. No p95
  certification below the inherited minimum 20 eligible samples.
- Sample active DB wait type at existing monitor cadence from the isolated
  test DB, excluding the monitoring connection. Only coarse allowlisted
  Lock/LWLock/IO/Client/other/no-reported-wait category counts, no PIDs,
  wait details or query text. Counts across snapshots are not duration,
  host CPU, DB CPU, and may miss transient waits. Test harness overhead
  differs from baseline; compare direction and attributable phases, not
  small before/after differences as proven optimization.
- Emit overall `IW17_CAPACITY_DISPOSITION`: failed, budget_breach,
  incomplete, or within_observed_budgets. A diagnostic breach retains
  evidence and stops escalation; OK test summary alone is not qualification.
  Insufficient samples, skipped stages, and unmet duration are never
  passing capacity claims. Existing stage results and assertions preserved.

## Risk disposition (no waivers)

| Risk | Evidence / decision owner |
| --- | --- |
| 12-user Command/Reporting thresholds | High, unresolved; F owner to run attribution, engineering to analyze phases and implement/verify evidence-supported correction or establish local harness limitation with documented staging follow-up. No capacity claim. |
| AI/email/employee tails and pagination one-offs (B) | Diagnostic; inspect attribution rows under the same load; no proven budget breach; no speculative tuning. |
| Installed dependencies/advisories and deployment configuration (A) | Open; owner isolated pip check + trusted advisory scan of actual installed environment; record affected versions/IDs if any. No remote production scan or auto-upgrade. |
| Auth/session, tenant/media, financial and governed actions | Owner-local scoped A acceptance, subsequent targeted D/E; exact-candidate CI and actual sandbox edge/media review open. |
| DB restore/media, provider PITR/RPO/RTO, worker failover/rollback (D) | Local synthetic restore proved; real backup/provider and staging drill open, no RTO extrapolation. |
| External alert/dead-man, host separation and provider telemetry (E) | Local qualified collector behavior; actual external provisioning/expiry/receipt/staging proof open. |
| Mandatory exact-candidate CI, existing branch rules and browser gates | G after explicit authorization; no bypass, no deploy; IW18 owns rollout decisions. |

## Owner-local evidence commands (Windows CMD)

Use current feature SHA and existing isolated `config.settings_test`
settings, local test PostgreSQL/Redis, no live providers.

```
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_attribution apps.internal_ops.test_iw17_attribution_integration apps.internal_ops.test_iw17_workload apps.internal_ops.test_iw17_performance_metrics --settings=config.settings_test --noinput
set IW17_CAPACITY_PROFILE=attribution
python manage.py test apps.internal_ops.iw17_capacity_acceptance --settings=config.settings_test --noinput > iw17-capacity-attribution.log 2>&1
set IW17_CAPACITY_PROFILE=
python -m pip check
```

Share sanitized attribution log, exact SHA, focused result and pip check.
Do not submit secrets or customer logs. For dependencies, follow the existing
Batch A advisory procedure: trusted scanner from a separate audit environment
against the exact installed target environment or sanitized resolved input,
record advisory IDs and scanner version/date; do not silently install or
change runtime requirements. Report tool unavailability as a blocker.
No need to repeat earlier suites unchanged. After attribution, execute
targeted source correction/regressions if warranted; preserve original B
serial and C smoke budget comparisons and final G requirements.

## Actual implementation checks

Five benchmark/test modules implemented/modified. Python compilation and
22/22 scratch stdlib tests passed (0.004s: new attribution tests plus existing
B/C helpers). Three new Django middleware tests authored, not executed in
scratch (no Django/full application/PostgreSQL test runtime). Explicit
attribution profile not executed, no independent DB/host evidence and no
claim of lower latency. This is the first consolidated F implementation
checkpoint, **not Batch F acceptance**. Runtime optimization deliberately
deferred until measured evidence. No CI/PR, merge or production changes.

## F.3.1 — Owner attribution review and matched connection-lifecycle experiment

2026-12-18. Owner reported focused **25/25 passed (0.016s)**. Independently
parsed supplied `iw17-capacity-attribution.log`: explicit PostgreSQL
test **1/1 OK (94.348s)**, 1,000 synthetic workspaces, 42-operation mix,
numeric IPv4, Windows Python 3.12.7, PG server version 190000, LocMemCache.
Exact local SHA unprovided; feature HEAD verified
`78378975bce7edade5753aad3c47349f452b1e98` at review. Actual log reviewed,
not independently executed; raw log not committed.

| Stage | Users | Attempts (all expected) | HTTP paired | Peak client backends | Free ordinary slots min |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1 | 84 | 82 | 2 | 95 |
| Sustained | 4 | 168 | 164 | 5 | 92 |
| Peak | 8 | 336 | 328 | 9 | 88 |
| Saturation | 12 | 504 | 492 | 13 | 84 |
| Recovery | 2 | 168 | 164 | 3 | 94 |

1,260/1,260 expected outcomes, 1,140 HTTP 200, 90 expected 403, 30
service admissions; all five stages confirmed unique admission/audit and
returned to one test DB client backend. All 1,230 HTTP timings complete,
one new database connection per request (all per-route connection maxima
and medians equal one). No unexpected outcome or headroom stop.
Saturation had complete 24 observations each for Command Center and
Reporting; other budgeted operations insufficient samples. Endurance
not attempted after breach. Disposition correctly `budget_breach`.
No qualification at 12 users.

| Route, 12 users | Budget ms | Total p95 ms | App wall p95 ms | Connect p95 ms | SQL execute p95 ms | Queries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Command Center | 400 | 898.31 | 757.40 | 335.75 | 302.83 | 11 |
| Reporting | 500 | 1101.33 | 1072.98 | 315.78 | 552.08 | 21 |

First-stage per-route connect p95 113.48/107.34ms, SQL execute p95
64.34/65.73ms. At 12 users Command and Reporting paired slowest-5% median
client totals 973.91/1119.93ms, app wall 666.95/1095.51ms, SQL execute
272.25/527.38ms, thread CPU 70.31/171.88ms. Component p95s are not
additive. Command has an observed TCP maximum 526.48ms; overall 12-user
TCP p95 44.57ms. Reporting's paired slowest-tail median TCP 12.40ms:
predominantly server-side in these samples. Sampled 70 saturation
snapshots counted 86 active-no-reported-wait backend occurrences and
no lock/LWLock/I/O wait occurrences; does not exclude brief waits.
Process CPU 25.063s / 23.242s wall (not host utilization).
Across other routes, elevated SQL execution observed e.g. Automation
611.67ms p95 (12 samples), AI 429.04ms (24). Query counts fixed across
stages. Broad concurrency effect, not proof of individual bad SQL or
specific DB lock. Current dev source already supports persistent
connections with health checks (default 60s non-debug) and optional
transaction pooling; Django test settings explicitly use CONN_MAX_AGE=None.
The previous HTTP harness uses new server request threads, hence new DB
connections despite persistent connection setting. Actual deployment
worker/connection topology must still be verified separately. No change
to production configuration warranted from these measurements.

### F.3.2 — Controlled worker-local connection reuse contrast

New explicit `iw17_connection_reuse_acceptance` uses Django's WSGIHandler
directly on bounded fixed workers in an isolated PostgreSQL TransactionTestCase.
It runs the exact 42-operation mix and seed, 12 workers, one pass per worker
per condition, order fresh_a/reuse_a/reuse_b/fresh_b (2,016 operation
attempts total); paired conditions differ only by forced connection close
before each operation vs worker-local reuse. No real network or sockets:
TCP=0 sentinel; direct WSGI latency only, not HTTP capacity or production SLO.
Fresh request authentication, role and business gates, response rendering
and lifecycle signals remain active; consume and close every response;
no cached identity/response or changed database configuration. Both modes
retain report admission idempotency and audit, injected test-only numeric
timing, and connection headroom; close DB connections from owning worker
finally even on failure and assert stage drain. Require one new connection
per successful read in fresh mode, at most 12 read connections in reuse;
otherwise report failure, not simulated improvement. Compare paired repeats
and read-phase connect/SQL times against unchanged original thresholds as
diagnostics only. No change to original HTTP test thresholds or its disposition.
If connection reuse substantially improves direct WSGI, treat connection
churn as a measured contributor and carry remaining HTTP latency to the
authorized staging realistic worker/pool topology; if both remain slow,
inspect further evidence rather than weaken security. No runtime tuning.

Scratch compilation passed; 25/25 pure tests passed (0.017s) including three
new direct WSGI body/closure and cleanup regressions. Full Django/PG contrast
not executed here. Owner local next commands (Windows CMD):
```
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_connection_contrast apps.internal_ops.test_iw17_attribution apps.internal_ops.test_iw17_attribution_integration apps.internal_ops.test_iw17_workload apps.internal_ops.test_iw17_performance_metrics --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw17_connection_reuse_acceptance --settings=config.settings_test --noinput > iw17-connection-contrast.log 2>&1
python -m pip check
```
Expected focused 28 executions. No repeat previous attribution run while
unchanged. Submit sanitized contrast log and dependency integrity result.
Advisory evidence still pending; no discretionary CI, merge or activation.

## F.3.2 — Owner connection contrast evidence (2026-12-18)

Owner reported focused 28/28 passing (0.025s). Independently parsed submitted
`iw17-connection-contrast.log`: explicit test 1/1 OK (80.921s), 
four counterbalanced direct WSGI stages, 12 workers each, 504 attempts each.
Local exact SHA unprovided; verified remote feature
`e4e1f5e7615e2ce028d3fefa593840e16fe06e9e`. All 2,016 attempts expected
(1,824 success, 144 intentional denials, 48 service admissions), 1,968 paired
read phase observations, four unique report/audit and drain validations.
No headroom stop; peak sampled 13 ordinary client backends, min 84 free
slots, one before/after. No sampled Lock/LWLock; brief Client/IO observed.
No raw log committed.

| Condition | Time s | Expected ops/s | New read connections | Command p95 ms | Reporting p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh A | 24.383 | 20.67 | 492 | 963.79 | 1241.73 |
| Reuse A | 14.366 | 35.08 | 12 | 1382.83 | 919.92 |
| Reuse B | 14.687 | 34.32 | 12 | 1371.96 | 793.44 |
| Fresh B | 21.377 | 23.58 | 492 | 1065.53 | 1186.45 |

Matching two passes each, reuse reduced observed new read connections by
97.56% (984 to 24), combined elapsed 45.760s to 29.053s (36.51% reduction),
aggregate expected throughput 22.03 to 34.70/s (57.51% improvement).
Combined process CPU 46.70 to 29.14s; roughly one CPU-second per elapsed
second in both modes, but not measured host utilization. All conditions
still breach original diagnostic budgets 400/500. Reporting p95 improved
in both reuse passes while Command p95 worsened in both; do not present
throughput improvement as per-route latency remediation. Command reused
median application wall 1048.89/1116.00ms with SQL execute medians
32.19/26.40ms, thread CPU medians 54.69/62.50ms; the residual is consistent
with local scheduling/CPU contention but neither GIL contention nor
specific template CPU cost proven by this log. Reporting reused p95
793–920ms, SQL execute p95 634.87–656.21ms, zero observed reconnects for
Reporting, so remaining DB/application contention is not explained by
connection setup. Single-process WSGI on Windows is not configured Gunicorn
gthread multiprocess topology (repository defaults up to four workers,
two threads each; actual deployment settings unknown). No HTTP or
production SLO claims from direct WSGI contrast.

## F.4.1 / F.5.1 — Narrow presentation work reductions

Source review found two avoidable per-request costs consistent with CPU
pressure; neither is established as the dominant tail-latency cause.
Implement bounded, output-preserving corrections rather than changing
authorization, audit, queries, snapshots, template layout or worker
configuration:

- Command Center renders up to four 90-day daily tables and potentially
  four bar charts, formatting each repeated UTC day separately. Cache
  the two existing Django date-filter formats only in the current
  authorized chart projection. All daily rows, measured zero, missing
  states, chart titles, locale, definitions and no-store remain; at
  four 90-day charts with coverage, 720 formatting calls become at most
  180 (75% reduction); no-measurement case 360 become 90. No shared cache
  or per-user authorization state. Keep original day values available.
- Reporting workspace already builds a validated minimized snapshot
  containing every authorized daily row. Group rows by metric, preserve
  all choices and the measured-zero-aware default selection, then
  materialize observation dictionaries and Decimal values only for the
  selected daily chart. Preserve summary cards, prior/change/lineage,
  supplemental rows, all chart points and export/snapshot/hash contract.
  No query or fresh identity/permission check removed. Explicit metric
  selection, stale/suppressed/missing state and signed/zero values
  are preserved. No change to source evidence or report artifacts.

Four new Django SimpleTestCase regressions cover date-format count and exact
display parity, no-coverage rows, selected chart observation count, zero,
signed value, missing/stale/suppressed and explicit/default selection.
Scratch compilation passed, 800 exact before/after comparisons of the
actual pure reporting presentation function with synthetic minimized rows
passed (AST-isolated execution, not Django); 25/25 existing pure helpers
passed (0.018s). No Django runtime or after-change latency measured here.
Do not claim existing p95 remediation or production performance gains.
Owner-local commands from exact updated branch:
```
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_presentation_remediation apps.internal_ops.test_iw5_dashboard apps.internal_ops.test_iw15_workspace apps.internal_ops.test_iw15_business --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw17_connection_reuse_acceptance --settings=config.settings_test --noinput > iw17-connection-contrast-after.log 2>&1
python -m pip check
```
Repeat matched contrast only because the two presentation paths changed.
Compare against the recorded matched conditions, retain both budget
breaches if persistent. No speculative query/authorization cuts or runtime
config changes; if residual single-process contention remains, explicitly
carry it to separately authorized representative multiprocess staging
capacity acceptance, along with original 2-user local qualification and
required final CI. No approval, merge, CI or production changes here.
Dependency integrity/advisory evidence not yet supplied.

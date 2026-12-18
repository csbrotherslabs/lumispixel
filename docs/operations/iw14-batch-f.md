# IW14 Batch F — Enterprise Hardening & Final Acceptance

Owner approved Batch F on 2026-12-17. Parent `28be6b99b675982e0b13dd8735c5d4fad5e9afaa`; feature branch `feature/iw14-business-growth-intelligence`; verified dev base `cf1060bc7c92f55e4dd9e84992cddcb1edb5fde2`. No PR, CI execution, merge or production deployment in this implementation milestone. Acceptance is pending, not passed.

## Hardening candidate

- Growth activation and retention rate, numerator and denominator share a single presentation gate. Complete disjoint, measured same-run component pairs required; each daily denominator must be at least 10. A known small daily or exact denominator suppresses the whole linked family; missing/stale/unpaired daily observations cannot be bypassed with a larger exact total. A contradictory exact pair makes the aggregate unavailable. Daily retention trend uses the same daily gate. No new facts, dimensions, metrics, rights or request-time source scans. Strategy target actuals use the same gate and must agree with the authorized current exact snapshot before actual, attainment or review signal is returned.
- This is a conservative minimum-cohort gate, not general complementary suppression or proof against arbitrary auxiliary-data differencing (e.g. small numerator/complement in a large cohort). Canonical snapshots remain unchanged for isolated reconciliation; certification of all downstream readers/exports and production privacy policy remains a rollout blocker. No new growth export/drilldown route or grant.
- Existing duplicate capture/projection race plus competing revision race (one winner, one conflict); isolated-test database guard for explicit concurrency and Chromium gates. Existing foundation failure injection, rollback/replay, tenant scope and reconciliation suites retained. No model or migration additions in F.
- Existing Django CI required job names, trigger branches, full suites, migration checks and IW13 browser gate preserved. Explicit no-skips IW14 SQLite and PostgreSQL A–E regression (including F hardening and sidebar), PostgreSQL concurrency/scale and five-width Chromium gate with six tabs, two themes, screenshot artifacts. Evidence logs use existing skip-report mechanism. Existing workflows remain frozen until CI authorization; feature pushes do not trigger the current CI.
- Scale gate is a synthetic **read-only** workload: 10k/100k accounts, 1k/10k workspaces, 100k/1M raw synthetic events, 400-day snapshot history, 90-day overview and selector, 20 warm samples per scale/operation. Targets p95 selector <=250ms, authenticated rendered GET <=400ms, <=5 selector queries / <=15 GET queries, no fact/projected-day scan, <=2 query growth. Evidence printed in IW14_SCALE JSON lines. Synthetic raw rows are deliberately pending, not reconciled production facts; the snapshots are separately seeded. This is not an ingestion, capture, cold-cache, mixed workload or production benchmark. No performance results yet. Timing uses Django in-process client, not browser/network. Discovery's remaining baseline/common-route comparison, cold samples, mixed reads/writes, ingestion/producer overhead, 15-minute capture/lag, skew and query-plan evidence remain open; do not certify capacity or final enterprise acceptance until measured or owner explicitly accepts a documented scope exception.

## Validation instructions and release gates

Use the repository's isolated test settings. Record exact candidate SHA (git rev-parse HEAD), commands, database and outcomes; use PostgreSQL 18 for locking/scale, not SQLite. Do not run synthetic scale against any shared/production environment. No skips in explicit gates; full regression skip inventory must be reviewed under existing policy.
```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw14_foundation apps.internal_ops.test_iw14_batch_b apps.internal_ops.test_iw14_batch_c apps.internal_ops.test_iw14_batch_d apps.internal_ops.test_iw14_workspace apps.internal_ops.tests_sidebar.InternalSidebarShellTests.test_leadership_navigation_precedes_operations apps.internal_ops.tests_sidebar.InternalSidebarShellTests.test_shared_shell_accessibility_contract --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw14_concurrency_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw14_scale_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw14_browser_acceptance apps.internal_ops.iw13_workspace_browser_acceptance --settings=config.settings_test --noinput
```
Run functional suite once in SQLite (LUMISPIXEL_TEST_SQLITE=true) and once in PostgreSQL (LUMISPIXEL_TEST_SQLITE=0). Chromium requires installed Playwright Chromium. Optional IW14_BROWSER_ARTIFACT_DIR for screenshots; inspect all captures manually (five widths, all tabs and both themes). Preserve screenshot/log artifacts from CI; owner local IW13 responsive pass and older batch results are historical, not exact candidate evidence. Run full required workflows on exact merge candidate after CI authorization; inspect statuses, logs, no-skips evidence and candidate/merge base. Explicit approval required for merge into dev; production deploy independent.

## Migration and rollback

Existing A–D additive migrations only; F changes code/tests/docs/CI. Before any eventual deployment confirm applied migration plan and backups with operator; validate clean PostgreSQL 18 migration, migration drift, constraints and rehearsal on isolated database. Keep capture and processing disabled outside isolated test settings. Roll back application code to previously accepted compatible revision; leave additive tables in place rather than reverse destructive data migrations. Do not drop events/plans, purge rows, re-enable producers or replay jobs as a rollback shortcut. If evidence fails, halt release and preserve sanitized logs, revert only the implicated non-destructive changes on feature branch, rerun exact gates. No runtime schema reversal or production database operation authorized. Source consent, coverage, retention/holds, deletion lineage, privacy/export, paid/marketing evidence and operator rollout approval remain required before live activation. No outbound operations, experiment assignment, billing, tracking or automatic disposal.

## Status

Static source/YAML and pure privacy gate checks can be performed in the connector-only environment; Django/Playwright/PostgreSQL runtime unavailable here. See exact validation record below. Candidate implementation ready for targeted local testing, not final enterprise acceptance. No claim of independent rendered visual review, security certification or actual measured throughput. CI remains frozen until separately authorized; no merge.

### Static validation record — 2026-12-17

Eight changed Python files parsed successfully with Python AST. PyYAML parsed old/new workflows; verified identical workflow top-level trigger/permissions/concurrency values, job identifiers and properties, and original steps in their original order. Eighteen dependency-free assertions against the actual cohort summary function passed (valid weighted family, small daily and exact cohorts, incomplete/stale evidence, contradictory exact aggregate). No Django runtime, database test or browser execution performed in this environment. No migration files changed.

### Owner-reported targeted runs and concurrency fixture correction — 2026-12-17

Owner reported 30 functional tests passing (7.332s), one of two PostgreSQL concurrency tests passing (8.852s total), the scale acceptance passing (169.498s total runtime), and browser acceptance passing (24.076s). Results correspond to the four requested test runs by sequence; exact owner checkout SHA, full test commands, database version, per-operation benchmark metrics and screenshots were not supplied. The scale test elapsed time is not a read latency measurement. The strategy revision test failed before exercising the race: after TransactionTestCase flush, the migration-seeded Executive department was absent, so the real provisioning lock correctly failed closed. Restore only the required Executive department in the isolated fixture, following IW13 governance concurrency acceptance; assert that the losing revision raises the specific stale-revision validation error (not any validation error). Keep both real concurrent workers and unchanged one-winner/database assertions. No production code, permissions, model, migration or CI change. Source review confirms the fixture uses the real lock and matches the existing IW13 test setup. Focused rerun of the two PostgreSQL concurrency tests is pending; final CI/visual/manual/remaining performance evidence remains pending. No merge.

### Concurrency rerun — 2026-12-17

Owner reported `python manage.py test apps.internal_ops.iw14_concurrency_acceptance --settings=config.settings_test --noinput` passed 2/2 in 8.294 seconds after the fixture correction (remote correction candidate `9840aa39ca160523b09b47a1cf24e7fb23e4fc4b`; exact local checkout SHA was not supplied). All four targeted suites have now passed locally: functional 30/30, concurrency 2/2, scale 1/1, browser 1/1 (34/34 test cases across runs, 209.200 seconds total excluding the failed historical concurrency run). No new source or test changes in this documentation update. Final required CI, exact candidate validation, broader benchmark/production privacy limitations and manual visual evidence remain outstanding. Await explicit CI authorization; no merge or production activation.

## Owner-directed Growth Intelligence premium upgrade — 2026-12-18

Owner approved all ten visual/acceptance tasks as one consolidated follow-up
after reviewing the six-tab recording. Dedicated branch
`feature/iw14-growth-intelligence-premium` starts from verified merged IW14 dev
`f7610027c83d65d122117fdb97f4808f7cba8574`; protected IW15 candidate
`a48ff37be539ebbaad804af413e3589dfc3a145c` is not changed. No merge, deployment,
workflow edit, rollout, capture, paid billing, strategy execution or external
delivery authorization.

### Scope and preserved contracts

- G1–G6: shared internal hero, panel, KPI, badge, empty-state and control primitives;
  six-tab responsive card navigation; aligned filter and trend controls;
  domain-specific metric groupings for executive overview, registration and
  conversion, feature usage, mature retention/customer health, marketplace and
  marketing economics. Existing mature cohort counts/rates stay intact; do not
  present unrelated counts as nested funnel stages or invent cohort history.
- G7: strategy proposals and detail use the same surfaces, responsive row labels,
  compact empty state, preserved approval link and read-only reviewed states.
- G8–G9: canvas pattern adapted from IW15 Reporting Center for a fixed, tab-local
  authorized trend selector; only measured normalized points, explicit zero and
  unavailable marks, UTC labels, exact keyboard-accessible daily table and empty
  state. Suppressed linked period rates never appear in the new trend series.
  Tables use semantic headers, aligned values, grouped evidence and definitions,
  mobile row reflow; no fabricated metrics. Public heading all-property
  transitions were the IW15.7.3 cascade cause; scoped color/transition reset
  maintains theme contrast immediately. Public section padding was also observed
  in the fixture (90px mobile); reset only the Growth KPI/group/target sections.
- G10: new functional cases verify groups cover the authorized catalog exactly,
  rejected noncatalog/dependency keys, measured zero/stale/missing and suppressed
  series, empty state; existing browser gate extended with heading token and
  contrast, 44px navigation, aligned controls/cards, canvas redraw on theme
  change, compact phone table and keyboard/filter continuity. Existing assertions
  and CI wiring retained. Browser artifacts remain opt-in.

Files: `apps/internal_ops/iw14_workspace.py`, `test_iw14_workspace.py`,
`iw14_browser_acceptance.py`; `templates/internal_ops/growth/{base,workspace,strategy_detail}.html`;
`static/css/internal_growth.css`, `static/js/internal_growth.js`;
this record and engineering status. No schema, permission, source fact, registry,
snapshot computation, production settings or workflow changes. The trend selector
uses the existing selected-tab bounded history reads, never an additional raw fact
scan, and filters against fresh actor authorization. Separate branch uses the
already-merged shared lp components; Reporting Center is not imported as a
dependency while its independent branch awaits acceptance.

### Validation and next decision

- Python compileall and JavaScript node --check passed; template block structure
  smoke passed. 18 presentation contract checks using actual source functions,
  actual registry/cohort helpers and synthetic bounded-reader doubles passed
  (not a Django or database test).
- Chromium synthetic fixtures using the shared cascade and changed Growth CSS/JS:
  180 width (1440, 1024, 768, 390, 320), tab, theme transition and motion checks
  passed after correcting public section padding; minimum visible heading
  contrast 15.7243:1. Canvas redraw, control/card alignment, no document overflow
  and 320/390 metric-table reflow verified on the fixture. Desktop and mobile
  captures inspected; fixture is not a live Django page or acceptance certification.
- Full repository checkout and Django runtime are unavailable in this executor.
  Run the following commands locally on the exact new feature branch, with
  isolated test settings and installed Playwright Chromium; both database
  backends, existing scale gate and actual screenshot review are still required.

```
python manage.py test apps.internal_ops.test_iw14_workspace --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw14_browser_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw14_scale_acceptance --settings=config.settings_test --noinput
```

Repeat functional tests with `LUMISPIXEL_TEST_SQLITE=true` and
`LUMISPIXEL_TEST_SQLITE=0`; browser/scale use PostgreSQL for acceptance.
Set `IW14_BROWSER_ARTIFACT_DIR` to inspect actual populated and empty screens.
Full existing IW14 regression and required exact-candidate CI remain mandatory
before merge, after explicit owner approval. No new metrics or live rollout.


### Owner local and visual acceptance — 2026-12-18

Owner reported the three targeted runs passing, corresponding by sequence and
test counts to the functional suite (7/7, 4.903s), Chromium browser gate
(1/1, 29.835s), and scale gate (1/1, 157.605s), totaling 9/9 tests in
192.343s. Owner subsequently reviewed the Growth Intelligence page and
approved its visual experience. Exact local checkout SHA, backend, full command
transcripts, benchmark latency/query measurements and screenshot artifacts were
not supplied. Treat these as owner-reported targeted results and visual approval,
not independently executed tests or full CI certification. The implementation
candidate before this documentation-only update was
`a019845ec7ec73ed4d04a9e98b382a068f19e2e0`. Final required CI and integration validation
remain pending separate authorization; no merge or deployment.

Owner also directed deferring the full platform-wide dark-mode implementation
until after the client product addition. Keep current light/dark compatibility
and test contracts; do not introduce a new user-facing appearance setting,
expand rollout, or change existing gallery themes in this follow-up.

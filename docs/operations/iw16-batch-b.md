# IW16 Batch B — Unified Operational Intelligence & Action Management
2026-12-18. Owner reported Batch A targeted rerun 23/23, 27.884s and directed
Batch B. Verified feature parent `1b01708279ebeb5dae49fe4cf02e6023df72cfc3`,
unchanged dev `2e8c14dd9b8757fa2ed4da36346d4a94a691b847`, no open feature PR.
Continue feature/iw16-enterprise-workspace-integration. No CI dispatch, merge,
production configuration, provider calls or live activation.

## Scope and implementation
- Same Command Center route and active sidebar entry, with a separate
  Operational priorities view (?view=priorities). Existing overview retains
  its snapshot metrics, attention indicators, precise history and query path;
  no live priority query on that path. Priority GET does not run intelligence
  snapshot reads, schedule capture, probes, provider calls or recovery.
  Existing workspace access audit and employee access timestamp behavior remains.
- Fresh actor and existing scoped selectors: support (assigned and queue scope),
  pending approvals (including dedicated IW13 structural scope), incidents,
  system alerts, superuser-only automation findings, and four assigned/authorized
  IW13 registers. No new task, notification, incident, approval, assignment,
  metric, or worker. No grants or domain mutations. Source-specific links
  independently enforce permissions; no direct mutations from the projection.
- Visible priorities: active urgent/high, escalated, overdue or personally
  assigned support, visible pending approvals, active incidents/alerts,
  active automation findings and active permitted governance cases. Support
  waiting-customer status remains distinct; no SLA invented. My work is
  assigned records and own pending requests, not approval review authority.
  Department labels indicate routing, not permission to review. Domain
  headers link to original registers; not all source registers have a matching
  personal filter. No fake deadlines or generic cross-domain risk scores.
- Each source selects at most six rows (five displayed plus one more sentinel),
  uses stable domain-specific order and no full-scope COUNT. Empty sources are
  omitted; no fabricated zero metrics. Visible active incident suppresses its
  corresponding alert only within the same actor's incident scope. Source
  records can relate across domains, so no combined work total. Remaining
  system alerts link to the alert register, not nonexistent detail endpoints.
  No transaction-wide coherent snapshot claim; states can change before opening
  a source. No raw subject, message, customer ID, notes, approval payload,
  evidence identifier or provider diagnostic materialized in output.
- Reuses existing notification inbox/topbar, recipient-specific read/unread and
  visibility. Reviewed notification models/views and account model/URLs; no
  reusable internal preference configuration was established. Do not create
  opt-outs for mandatory security notices, new sends or preference engine.
  Report generation is still isolated/disabled outside validation; financial,
  growth, report recovery and other specialized workflows remain in their
  authorized modules. No claim of universal coverage of all business actions.
- Shared hero/navigation/buttons/badges/empty state and responsive tokenized
  priority grid. No global theme redesign or changes to accepted module pages.

## Acceptance and limits
Three changed/new Python files compile; all three changed/new template block
nesting checks pass; two CSS files balanced braces. Isolated actual helper AST
checks passed for six-row selection/five-row display, truncation, projection
minimization, unknown choice, ownership label and URL encoding using stub URL
resolution. These are not actual ORM, URL, view, responsive browser or security
test execution. No Django checkout/runtime in selected scratch environment.
Added six focused tests for department/record scope, minimized projection,
owner filter/revocation, alert/incident deduplication, terminal exclusion and
department routing, bounded query growth (selector <=15) and GET-only domain
state preservation. Exact query count and SQL latency unmeasured; sorting on
domain severity/due/creation may require larger scans, so review plans and
p95 under representative synthetic workload in F. Preserve Command Center
and all domain performance budgets; no production throughput or capacity claim.

Targeted local acceptance (isolated test settings):
```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw16_priorities apps.internal_ops.test_iw16_navigation apps.internal_ops.test_module_access apps.internal_ops.tests_sidebar apps.internal_ops.test_iw5_dashboard --settings=config.settings_test --noinput
```
Inspect priorities desktop/mobile and themes during E; exact-candidate full
regression, DB/concurrency, performance and browser required in F/G. No schema,
dependencies, workflows, notification preferences or provider changes. CI
triggers were previously verified feature-only pushes safe and unchanged; no
triggering PR. Next: owner local validation/review and Batch C approval.

## Owner acceptance
Owner reported 48/48 targeted local tests passing in 33.978s and authorized
Batch C. Exact local SHA, backend and command output beyond the test summary
were not supplied. No independent CI or browser acceptance is claimed.

# IW15.7 — Batch F: Premium Reporting Center Workspace Experience

## Scope and branch governance

Owner authorized F following 87/87 Batch E tests (26.870s, owner-reported).
Verified dev `f7610027c83d65d122117fdb97f4808f7cba8574`; feature parent
`cc8519a89d1c54d552fe0184ae987644afaab403`, five commits ahead, zero behind.
Same feature branch `feature/iw15-enterprise-reporting-center`.
No PR, remote CI request, dev merge, production deployment, external delivery,
capture activation, scheduler registration, grant expansion or new migration.

## Workspace

- Capability-gated sidebar immediately after Growth Intelligence under Command
  Center. Five consolidated views: Executive Overview, Report Catalog, Report
  Library, Scheduled Reports and Report Activity. Six catalog categories,
  32 code-owned definitions subject to existing source authorization.
- Server-rendered selected report only; no eager multi-report aggregation.
  Completed inclusive UTC date inputs mapped to the canonical exclusive-end
  period (maximum 92 days), monthly/quarterly executive defaults, complete-month
  infrastructure cost default, currency selection only when required.
- Shared shell, hero, KPI, badge, form, table and empty state components;
  local composition CSS with design tokens, 44px aligned controls, wrapping
  navigation, contained scroll tables, keyboard focus, responsive grids and
  existing light/dark theme support.
- Batch E's minimized projection drives current/prior values, deltas, lineage,
  coverage, observed time, scope and supplemental evidence. Explicit measured,
  stale, unavailable and suppressed states; no fabricated values. Native
  nonnegative daily chart, zero marker and missing gaps; signed values use
  the accessible daily table, never clipped into a misleading positive chart.
- Owner-scoped library cursor pages of 20, latest attempt and artifact state,
  expiry, cancel/recovery/download/test email actions using existing services.
  Activity shows up to 50 recent actual attempts, not payloads, raw audit logs
  or other owners' activity. Schedule list is bounded at 50; daily/weekly/
  monthly/quarterly schedule creation, pause and resume. Schedule creation
  deliberately does not collect arbitrary recipients or enable delivery.
- Read-only production preview; isolated setting required for all generation,
  artifact/library, activity, scheduling and distribution endpoints. Five
  governance definitions remain preview-only, including for superusers.
  Mutations are POST + CSRF, fresh application capability, source and
  owner checks; service-side idempotency, retry bounds, download revalidation,
  audit and email transport safeguards unchanged. No new aggregation engine.

## Validation

Python compileall passed. Dependency-light harness exercised existing A–E
contracts and actual PDF/XLSX/CSV renderers, then the new presentation
functions for all 32 definitions using synthetic source selector doubles;
verified suppression, missing values and chart gaps. This is not Django
template, real database, browser or end-to-end validation. Django/Celery
and Chromium executable unavailable in this environment. Added seven
Django tests and explicit Chromium test (five widths × two themes,
all tabs plus selected preview; alignment, overflow, keyboard,
actual POST admission). Run locally:

    python manage.py check --settings=config.settings_test
    python manage.py test apps.internal_ops.test_iw15_workspace apps.internal_ops.test_iw15_execution apps.internal_ops.test_iw15_foundation apps.internal_ops.test_iw15_business apps.internal_ops.test_iw15_finance_resources apps.internal_ops.test_iw15_operations apps.internal_ops.test_iw14_workspace --settings=config.settings_test --noinput
    python manage.py test apps.internal_ops.iw15_browser_acceptance --settings=config.settings_test --noinput

For screenshot evidence set IW15_BROWSER_ARTIFACT_DIR in local environment
and review light/dark at 1440, 1024, 768, 390 and 320 pixels.
Install local Playwright Chromium if absent. No change to required CI checks.
G acceptance includes actual rendered screenshot inspection, PostgreSQL
concurrency, privacy/revocation and tenant boundaries, migration/restore,
actual end-to-end performance budgets and final CI. Production execution,
automated distribution and recipient expansion remain separate gated work.

## IW15.7.1 — Owner-requested premium visual refinement

The owner reviewed the 65-second local screen recording and rejected the
visual quality of F. Observed defects: white section headings on a pale
surface, excessive space and repeated KPI icons, clipped trend selector,
vertical scrollbar inside native-meter plot, centered/overloaded metric table,
flat catalog lists and unfinished-looking disabled states. Owner authorized
all ten corrective subtasks in one consolidated batch. Verified parent
`29125ca8e075b4ca78185bc5924b2143fd1d2fa7`; dev remains
`f7610027c83d65d122117fdb97f4808f7cba8574`, six ahead, zero behind before
refinement; no open IW15 PR.

### Changes and acceptance criteria

- Semantic foreground scoped to Reporting Center h2/h3; shared dark hero,
  navigation order, inherited light/dark choice and design tokens unchanged.
  No global CSS change. Compact controls use the canonical 44px height and
  align on shared row bottoms. Search consumes available space; trend selector
  has a wider responsive basis and full selected metric name in the title.
- Executive/individual report heading and date/filter panel condensed; prior
  window displayed inclusive UTC (canonical exclusive period remains in
  context). Existing KPI primitive with no repeated decorative icons; values
  grouped with exact decimal precision, monetary cents padded without rounding.
  Change is neutral, not universally classified as favorable.
- Replaced native vertical meters with a local dependency-free canvas plot.
  Decimal-based presentation scale, readable tick labels, explicit baseline,
  signed bars, measured-zero circles and non-measured gaps. Rendering is
  resize/theme-aware and bounded by the container, device pixel ratio capped
  at two. JSON contains only normalized positions, zero flags, axis labels and
  date endpoints; no raw source data, suppressed values or IDs. Accessible
  daily table retains exact values and all explicit evidence states; no chart
  if no measured observations. No external chart calls or data aggregation.
- Catalog responsive compact category grid with meaningful domain icons,
  authorized report links, descriptive counts and preview-only labels.
  Library, schedules and activity use consistent left-aligned tables, compact
  actions, clear semantic statuses and actionable/intentional empty states.
- Metric detail table left-aligns metric names and right-aligns numeric
  evidence; definitions, sources, coverage, observation timestamps and version
  moved to keyboard-accessible native disclosure; current-only scope preserved
  and supplemental evidence remains accessible. No discarded metric evidence.
- Services, access grants, source contracts, period validation, export payloads,
  generation/scheduling/notification/download/recovery guards, isolated
  delivery, audit and DB schema unchanged. No migration, PR, discretionary CI,
  merge, production deployment or feature activation.

### Refinement validation

- Python compilation and JS syntax checks passed.
- Previous dependency-light A–E contract/render smoke plus refined presentation
  over all 32 report definitions passed using synthetic selector doubles.
  New pure checks tested signed scale, all-zero, unavailable, decimal formatting
  including full precision, normalized range and suppressed/missing gaps.
- Node canvas-command harness (not real rendering) passed at 960/700/390/240px:
  signed bars, actual zero marker, missing gap, bounded drawing, device pixel
  scaling. Ten static template fixtures rendered via a Jinja compatibility
  stand-in (five views, enabled and read-only); not actual Django rendering.
- Added two Django presentation tests; extended existing no-skip Chromium
  acceptance with theme foreground, chart render and overflow, numeric/table
  alignment, keyboard lineage and exact zero payload assertions, and JS page
  errors. Django not installed; local Chromium launcher tried but underlying
  executable missing. No assertion of passing real-browser/visual acceptance.
- Owner should run targeted functional suite and explicit browser acceptance
  from F above; use the screenshot artifact directory for visual review before
  approving G. Do not consider visual acceptance completed from static evidence.

## IW15.7.2 — Card surfaces and row alignment

Owner reported **25/25 functional tests passed in 6.782s**; browser log
reported 30 failed width/tab subtests at the heading foreground assertion
(15.691s). Exact local SHA/check command for the 25 tests was not supplied.
Owner's follow-up recording showed four uneven catalog cards and two orphan
cards, standalone headings, navigation and report comparison/filters using
inconsistent card boundaries. Owner requested aligned rows and background
cards. Parent `d4f19b759a3751c52f549d48ae110278c3f72dad` verified on the
same feature branch, seven commits ahead of unchanged dev, no open PR.

- Catalog now uses three columns at work-area widths above 900px, two at
  intermediate widths and one at narrow widths; single/pair filtered results
  use appropriate columns. Equal row height, shared header height and first
  link baseline, uniform list-row minimum height without fake rows or clipped
  content. Breakpoints use work-area container width so open/collapsed
  navigation does not create orphan rows.
- Navigation uses the shared panel surface, balanced five-column desktop
  grid, balanced wrapping on tablet/phone. Catalog title/search and
  report title/period/compare controls each share a card. Current-only
  scope moved into the same card and empty catalog state is card-backed.
- Catalog, date/currency, trend and generation controls use grid and shared
  44px controls; numeric card rows and KPI label/value/footer structure use
  consistent gaps and stretch. Existing library/schedule/activity panels
  retain surfaces and now share a consistent heading divider. No changes to
  data, authorization, generation, scheduling, source evidence, export,
  delivery, navigation order or production activation.
- Browser gate retains exact semantic foreground comparison and adds
  contrast >=4.5 on actual opaque heading background. Replaced temporary
  inline-style reference node with canonical color normalization via canvas
  and diagnostic heading/color/token/background values; frame-synchronized
  theme changes, individual theme subtests, card-backed title/nav and
  catalog column/row edge/first-link alignment assertions. Existing
  chart rendering, control heights, overflow, keyboard and POST assertions
  retained. The cause of the old assertion mismatch is not independently
  confirmed; real browser rerun remains mandatory.

Python compileall, balanced template blocks, CSS structure and 10 static
template fixtures (Jinja stand-in, not Django) passed; static fixture also
verified card-backed h2/h3, nav and six-category catalog. No independent
Django or actual Chromium runtime in execution environment. No required
test skipped or weakened, remote CI not requested, no PR, migration,
merge or deployment. Await owner local test and visual review of corrected
workspace before G. Use F's functional/browser commands above.

## IW15.7.3 — Theme cascade and browser acceptance correction

Owner reported 31 browser failures (18.179s); the supplied dark/320px
schedule, activity and preview diagnostics show foreground #191817 on
#1a1a1a/#121212 with ratios 1.0188/1.0565, despite the correct dark token
#f5f3f1. Other failure details were not supplied. Verified parent
`ad1a6a28cf926b304031417c3b8b814f056f1da6` on the existing feature
branch, eight commits ahead of unchanged dev; no open IW15 PR.

Root cause independently reproduced with actual branch CSS and local Chromium
on a synthetic reporting fixture in the shell's stylesheet order. CDP matched
the semantic token declarations; the public `global.css` Heading Tag Preset
applies `transition: var(--transition-base)` (all 0.5s ease-in-out) to heading
elements. The internal body lacks the photographer reduced-motion scope. On a
two-frame light-to-dark switch, the surfaces changed immediately while heading
color remained rgb(25,24,23), reproducing both reported ratios exactly. After
600ms the unchanged CSS reached rgb(245,243,241), confirming the transition
rather than selector precedence as the cause. Waiting for the animation in
the test would hide a real transient contrast defect.

- Disable that transition on reporting h2/h3 in the existing scoped semantic
  heading rule; no global override, palette change, hardcoded color, or
  layout change. Preserve IW15.7.2 row/card/control styles, shared hero,
  access and service contracts. No model, migration or JS changes.
- Keep every existing browser assertion; additionally require the computed
  heading transition property to be none and report its value on failure.
- Local targeted validation: Chromium/Playwright synthetic HTML with all local
  CSS imports and actual shell stylesheet order (network font omitted);
  reproduced both baseline failures, verified settled baseline, then passed
  180 theme/view/width/motion checks (6 fixture views, widths
  1440/1024/768/390/320, light-dark-light, reduced and normal motion).
  Minimum corrected heading contrast 15.7243:1. Python py_compile passed
  for the updated browser test. This is real browser CSS evidence, not
  Django-rendered pages or the full application browser gate.
- Full Django/Playwright acceptance remains owner-local: the execution
  workspace has selected source files only and Django is not installed.
  Re-run F's explicit browser command and review artifacts; report any
  remaining failures (including the additional unspecified failure).
  Batch G remains pending. No PR, remote CI dispatch, merge, deployment,
  migration, scheduling or delivery activation.

### Owner acceptance of theme correction — 2026-12-18

Owner reported the full local browser test passed (1 test in 17.867s) and
explicitly directed Batch G. Exact local SHA and screenshot artifacts were not
provided. This resolves the reported browser gate failure as owner-reported
evidence, not final exact-candidate CI acceptance. See [Batch G](iw15-batch-g.md).

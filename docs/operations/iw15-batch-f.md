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

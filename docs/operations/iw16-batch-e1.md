# IW16 E.1 — Approval workspace refinement and F fixture correction

2026-12-18. Owner requested approval workflow refinement after visual review,
and authorized resolving the F PostgreSQL test failure. Continue
`feature/iw16-enterprise-workspace-integration` from
`6613474d1bb450f0b8cfefd700ac8ec74da0654e` (dev
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`; no open feature PR).

## Approval workspace
- Compact shared hero, three scoped business KPIs, one register with aligned
  search/status/risk/my-request controls, clear filter, responsive table
  scroll region, separate empty and filtered-empty states.
- New request: one focused form, business-readable record type/reference
  and optional requested outcome (2000 characters, still subject to the
  existing serialized payload cap); default high risk and Executive/admin
  routing. Preserve entered business fields after failed validation.
  A user-entered reference is not a lookup, membership grant or validation
  of record existence. The old technical POST format remains accepted
  under the existing server validation, but is no longer presented in the UI.
- Request review: readable outcome, status, request metadata and notes,
  scoped audit timeline/link, explicit decision/cancellation actions,
  technical payload collapsed where applicable. Dedicated employee/customer,
  AI/Billing/commercial and Trust & Safety policies and execution remain
  authoritative. Do not turn approval into execution.
- No new model, migration, service, provider, schedule or task engine. No
  changes to scope predicates, review/execution authorization, review digest,
  audit projection, notification routing, or financial operations. The
  standard form rejects conflicting legacy/raw payload, invalid reference
  type and dedicated resource/remediation submissions. Scoped stylesheet
  reuses shared tokens, controls, KPI/empty-state templates, and existing dark
  compatibility without redesigning other pages.

## PostgreSQL failure diagnosis
Owner reported F functional 53/53 (45.572s), scale 1/1 (31.718s), and race
suite 2 tests with one setup error (8.063s). Exact local SHA, DB version and
scale metrics/plan evidence not supplied. In
`test_worker_and_recovery_race_never_double_commit`, the test setup failed
before the race: profile creation triggers billing subscription provisioning,
which requires an active Free plan. TransactionTestCase flush deletes the
migration-seeded catalog after the preceding test. Provision the isolated
Free plan before creating the synthetic profile in each setup, using the
existing Plan model; no change to billing services or race assertions.
This is a fixture correction, not successful concurrency evidence.
PostgreSQL repeat required.

## Targeted acceptance
Three governance regressions cover normal form submission, safe escaping,
department/own scope, audit/decision evidence, rejection of invalid or mixed
payloads, filtering, rejection, cancellation and no manual execution.
Existing governance/approval/record-scope and dedicated-domain tests remain
required. Extend IW16 Chromium acceptance through real form submission,
empty/filtered queue, review, five widths (1440, 1024, 768, 390, 320), two
themes, control height/alignment, table containment, focus, contrast, and
optional screenshots in IW16_BROWSER_ARTIFACT_DIR. Run:

```
python manage.py test apps.internal_ops.tests_governance apps.internal_ops.test_approval_scope apps.internal_ops.test_approval_validation --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw16_concurrency_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw16_browser_acceptance apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput
```

Concurrency requires PostgreSQL; all checks use isolated test settings.
Run functional gate on SQLite and PostgreSQL before acceptance. Browser
screenshots must be inspected; static checks are not visual or runtime
acceptance. Static checks passed: four Python files compiled; four template files checked
for template block and HTML tag nesting; approval CSS braces and all 22 used
shared token names checked. No full Django checkout available in scratch. No claim of
actual production capacity or exercised recovery. Discretionary remote CI,
PR, merge, production activation and external deliveries remain frozen.
Proceed to G only after owner confirms targeted retests and visual acceptance.

## Owner retest follow-up (2026-12-18)
Owner reported PostgreSQL concurrency 2/2 passing (9.064s). Exact local
SHA/version not supplied. Browser suite ran three tests in 52.912s with one
error: the new governed approval test called DB-backed Django force_login
inside Playwright's synchronous API event-loop context. Prepare both sessions
before Playwright, derive the approval reference from the actual detail
redirect, and verify the persisted approval and non-execution state after
Playwright exits. No production changes, disabled async safety checks or
weakened acceptance assertions. The attached governance log reports 25 tests in 47.706s with eight
failures in invalid-submission subtests: the server rejected the form but
its queued error was not rendered by the internal shell. Render a fixed safe
validation summary with role=alert in the bound create form and retain the
existing data and authorization checks. No global shell or other module
changes. Browser and approval functional acceptance remain pending on the
corrected candidate; no discretionary CI or merge.

## Owner alignment retest (2026-12-18)
Owner reported approval governance 25/25 passing (46.893s). The three-test
browser suite (59.626s) completed with two subtest failures, both at
1440px on the queue: hero action widths differed by 17.078125px in both
light and dark modes, against the existing maximum difference of 1px.
Shared .lp-button width:max-content prevents anchors from filling the equal
tracks. Scope the correction to the Approvals hero action grid: equal
minmax(0,1fr) tracks and full-width, border-box, stretched anchors, retaining
the existing narrow-width stacked layout. No shared stylesheet, template,
assertion or functional contract changed. Static CSS review passed; attempted
isolated Chromium check could not launch because the browser binary is not
installed. Exact-candidate browser retest remains pending. No CI dispatch,
merge or production activation.

## Owner request/audit refinement (2026-12-18)
Owner reported browser acceptance 3/3 passing (56.061s) following the
hero alignment correction. Exact local SHA not supplied; candidate branch
was verified at 7b24fe5557e2ebf5480d2b374220215bb33ca209. Owner's recording
showed the request form as a narrow centered column with oversized textareas
and Audit Trail as a tall hero, nested filter surface and centered grid table.
Deliver a narrow E.2 visual refinement:
- Request form: use full content width, compact request-details panel and
  review-routing/related-record panel, naturally ordered keyboard flow,
  bounded resizable textareas, consistent control heights and an aligned
  footer. Stack the panels/actions on small widths. Preserve all field names,
  actual validation, CSRF, bound values, review-only semantics and defaults.
- Audit: compact shared hero, three existing scoped KPIs, labeled aligned
  filters, one register with left-aligned actionable event summaries, action
  codes, target and timestamp evidence; local horizontal table scrolling,
  actionable empty states and existing keyset pagination. Export is a
  capability-gated native disclosure containing the original POST reason,
  CSRF, applied filter fields and 5,000-row limit; no export/security logic
  changed. Detail uses the projected category label and preserves the
  allowlisted evidence only. No new data sources, queries, routes, actions,
  permissions, or shared component changes.
- Preserve the accepted approval queue/detail UI. Extend the existing
  browser acceptance through audit register/detail across the five widths
  and both themes, export disclosure/filter retention, keyboard focus, table
  overflow and responsive request form. Add one governance regression for
  visible projected audit evidence, absence of private markers, capability-
  gated export and filter retention. Existing assertions remain.
Static validation: two Python modules compile; three Django template block/
HTML nesting checks and two CSS balance/shared-token checks pass; no ORM work
inside the Playwright context. Full Django checkout and usable Chromium
binary unavailable in scratch; exact-candidate functional and browser
retests required. No discretionary CI, merge or production activation.

## Owner request/audit acceptance and desktop rail follow-up (2026-12-18)
Owner reported the 26/26 governance tests passed (49.696s). The 3-test
browser suite completed in 60.554s with one failure in the historical IW4
desktop sidebar fit assertion after collapsing, reloading and expanding the
rail at 1440x900; both IW16 tests passed. The sidebar CSS was unchanged by
the request/audit refinement and this same fit gate has passed in earlier
owner runs. Exact local SHA, measured rail heights and cause of the recurrence
are not supplied. Harden the expanded desktop rail with an explicit remaining-
height flex basis and modest spacing reserve (1px row gap; section margins
6px/2px); preserve 32px desktop minimum, typography, independent scrolling,
mobile 44px targets, all navigation/authorization and focus behavior.
Measure after fonts and a rendered frame settle; retain the exact two-pixel
fit threshold and add geometry diagnostics on failure. No skipped tests or
overflow hiding. Full browser retest remains required; no Django/Chromium
runtime in scratch. No discretionary CI, merge or activation.

## Final owner browser retest (2026-12-18)
Owner reported all 3 tests passing in 62.194s using
`python manage.py test apps.internal_ops.iw16_browser_acceptance apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput`.
Verified feature entry HEAD `0c6d252613f7f0f4a8905dff301f5f26291f2e0e`;
local SHA/backend and screenshots were not supplied. Owner authorized final
Batch G and required CI, not merge or activation. See [Batch G](iw16-batch-g.md).

# IW13 Batch E — Premium Trust, Safety & Compliance Workspace Experience

Owner approved Batch D and authorized Batch E on the existing feature branch.
Verified parent: 0f0a67ab82d151542ca94fe67260ba357addee96; PR #1197,
feature/iw13-trust-safety-compliance, open and unmerged. Original dev base
84766d7a37dd0a7eb8ce164896009f851dd2911b. No new merge, deployment or remote
CI authorization. Prior Batch A–D domain/security contracts remain authoritative.

## Workspace and presentation

- One capability-gated Governance sidebar entry at /internal/trust-safety/.
  Overview shows real per-domain authorized active/attention/unassigned counts;
  links to security incidents, trust/safety cases, privacy requests (including
  biometric intake), and compliance/retention obligations.
- Each register provides scope-filtered status/classification controls,
  overdue/source filters where applicable, bounded forward keyset pages,
  minimized pending observations/referrals, intake promotion and administrator
  biometric receipt reconciliation. Case identity/assignment only; no raw reports,
  customer identifiers, vector/face/photo records or global data from hidden cases.
- Detail pages show persisted state, assigned employee, timestamps, disposition,
  scoped deadlines, retention proposal/version/advisory cutoff and review hold.
  Retrieved evidence references are minimized, and opening a source invokes the
  pre-existing source-specific authorization/audit services. Existing approvals
  remain the sole decision workspace with independently scoped approval links.
- State/permission-dependent controls for opening cases, investigation severity
  and transitions, scoped evidence links, review requests, independent closure,
  admin assignment, configured deadlines and retention versions/review holds.
  Case/action/actor/revision-bound signed POST forms, CSRF and existing service
  locks/checks prevent stale/forged mutations. All actions delegate to existing
  IW13 services. No new enforcement, global legal hold, export, automated
  deletion, data-rights fulfillment certification or approval execution.
  Assignment menu presents up to 200 eligible Trust & Safety employees.
- Existing customer-owned support ticket detail gains signed privacy intake
  control with classification and opaque receipt. Existing JSON clients retain
  the prior response behavior. HTML form uses a redirect and persisted receipt;
  does not mutate support conversation or ticket status. Account-level verification
  is not identity proof or confirmation of fulfilled rights.
- Reuse internal shared hero, tokenized cards, KPI/badge/empty-state includes,
  internal forms/tables and mobile shell. Feature CSS uses responsive grid,
  wrapping navigation, aligned filter controls, scroll-contained tables and
  accessible native headings/labels/details/keyboard focus. No UI framework,
  schema migration, raw evidence, fabricated metrics or new role grants.

## Acceptance evidence

- SQLite consolidated suite: 72 tests passed, no skips:
  `DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py test apps.internal_ops.test_iw13_workspace apps.internal_ops.test_iw13_governance apps.internal_ops.test_iw13_foundation apps.internal_ops.test_iw13_safety_cases apps.internal_ops.test_iw13_security_operations apps.core.test_help_center_v2 apps.core.tests_help_center --settings=config.settings_test --noinput`.
- Expanded targeted workspace suite: 7/7 SQLite, 7/7 PostgreSQL loopback;
  tests cover authorization, cross-case isolation, actor/target/revision binding,
  CSRF, signed customer privacy intake, assignment/configuration, minimized
  referrals, retention hold and independent release, keyset pagination and
  bounded query growth. PostgreSQL local pgserver build does not include pg_trgm;
  old unmanaged index migrations 0015/0017 omitted in memory as in Batch D;
  tracked migration files unchanged. Exact test label:
  `apps.internal_ops.test_iw13_workspace`.
- Isolated Django check, migration drift and Python compilation pass. No new
  schema migration. Staged diff whitespace checked.
- Browser acceptance added (five viewport sizes, responsive document width,
  control alignment, keyboard disclosure/focus, case transition, customer
  privacy form). Local browser attempted; installed wrapper has no Chromium
  executable, and Playwright browser download is blocked by network policy
  (HTTP 403). Thus browser/visual acceptance is pending, not passed. Added
  dedicated no-skips gate and log artifact to existing Chromium CI job.
  Full static asset verification and actual narrow/wide render require CI.
- Final CI intentionally frozen on feature branch; user must authorize exact-
  candidate acceptance. No production changes or merge into dev.

Next: owner review of Batch E; run final required CI on exact candidate, address
actual failures and complete visual review before acceptance. Maintain the
existing Batch A–D review-only boundaries and separately reconcile engineering
handover documentation with dev before any explicitly approved merge.

## Final acceptance correction — 2026-12-17

Owner authorized final CI and responsive visual refinements; merge remains a
separate decision. Candidate `8550db85db78dc562f560c497d2fb0e7149a15bf`
reconciled the status snapshot with verified dev without application changes.
[First acceptance workflow](https://github.com/csbrotherslabs/lumispixel/actions/runs/50110634224):
Chromium reported a consistent 10px bottom-edge mismatch between filters and
buttons at 1440px in all four registers, and could not locate the exact severity
label after keyboard disclosure (the accessible combobox was present). The
remaining viewport and journey assertions were therefore not established.

Correction: reset scoped form label/control margins, retain common control height
and responsive wrapping, separate action labels from their controls with explicit
for/id linkage, preserve the original assertions and add exact accessible role/name
verification. Capture synthetic-data screenshots for all tested routes and widths
in the existing IW13 log artifact (14-day retention); no gate or security/service
contract weakened. Targeted SQLite `apps.internal_ops.test_iw13_workspace` returned
7/7 passing, system check clean; Python compilation and diff whitespace check
passed. Local Chromium executable remains unavailable; exact-candidate remote
browser rerun and visual review remain mandatory before acceptance.

## Owner-directed premium refinement on IW14 — 2026-12-17

Owner reviewed the five-tab desktop recording and authorized consolidated presentation refinements on `feature/iw14-business-growth-intelligence`; parent `dab01903ca98ab749d36896b930163284f7ecc1e`, dev baseline `cf1060bc7c92f55e4dd9e84992cddcb1edb5fde2`, no open IW14 PR. The recording showed inherited public form height (57px versus the internal control-height token), unequal filter/recovery controls, duplicate KPI vertical margins, centered body cells under left-aligned table headings and an expanding header disclosure for case creation.

- Keep shared dark hero, all five capability-filtered tabs, existing legitimate counts and compact two-column overview; reduce spacing and improve metric hierarchy, register link accessible names, empty states and secondary panels. Reuse shared KPI, badge, form and table primitives. Scoped `static/css/internal_iw13.css` resets intrinsic height and control margins, aligns input/button edges, removes duplicate KPI margins, sets deliberate four/two/one KPI columns, and aligns table body/header columns with horizontal separators and visible case links. Preserve scroll-contained tables, existing dark token inheritance and scope-limited changes.
- `templates/internal_ops/iw13/register.html` separates labels/controls, groups filter and recovery actions, preserves all option values, and uses progressive enhancement via `static/js/internal_iw13.js`: native modal moves the existing signed POST form (no cloning or alternate endpoint), initial focus on classification, explicit cancel, native Escape and focus return. Native details/form remains available with no JavaScript or unsupported dialog API. No script on registers without authorized create access. No new routes, APIs, data, assets from third parties, permissions, actions, database migrations or service changes. All existing authorization, signed versions, CSRF and review-only constraints preserved.
- Extend `apps/internal_ops/test_iw13_workspace.py` for native signed creation, unsigned rejection and privacy create absence; extend `apps/internal_ops/iw13_workspace_browser_acceptance.py` without removing existing checks: five widths, equal control heights, dark-state overflow, table alignment, modal non-displacement, focus, Escape/Cancel, native fallback and real signed creation. Existing security, customer privacy journey, governance, and query-growth tests retained.

Local checks passed: Python AST parse and py_compile of modified test modules, Node `--check static/js/internal_iw13.js`, CSS brace balance, static equality of POST names/hidden values/CSRF tags, original route references, classification/filter options and pre-existing permission conditions. Targeted synthetic browser fixture attempted with Playwright and `/usr/bin/chromium`, but wrapper failed (exit 127, Chromium executable missing); no actual browser render or visual certification. Django and full checkout are absent. Verify on the owner's isolated local environment using the exact branch candidate:

```
python manage.py test apps.internal_ops.test_iw13_workspace --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw13_workspace_browser_acceptance --settings=config.settings_test --noinput
```

Use PostgreSQL and Playwright Chromium for the second command, optionally set `IW13_BROWSER_SCREENSHOT_DIR` to an existing synthetic artifact folder; inspect the overview, all four registers, populated/empty states and modal at 1440/1024/768/390/320 widths. Prior IW13 accepted candidate evidence remains historical, not certification of this refinement. Existing workflow triggers unchanged and no triggering PR opened. CI frozen pending explicit acceptance authorization; no merge into dev or deployment.

### First local refinement validation and narrow-viewport correction — 2026-12-17

Owner reported `apps.internal_ops.test_iw13_workspace`: 8/8 passing (3.828s), and `apps.internal_ops.iw13_workspace_browser_acceptance`: 1 test in 26.904s, failed with three 320px subtests (security, safety, compliance). The reported viewport-relative register y positions changed by 680/703/714px on click, from below the 900px viewport to around y=415; this is consistent with Playwright scrolling a below-fold trigger into view, not evidence of register reflow. Exact owner checkout SHA not supplied; branch parent verified `b0b611aa3d0fb607f85e674878d23180581416cb`. No functional failures reported. Browser acceptance is not passed.

Correction: explicitly scroll the trigger into view before the test's baseline; compare the register's document-space x/y/width/height at the original 1px tolerance (not viewport coordinates). Independently require scroll position to remain within 1px from the post-scroll baseline when opening and after Escape/return focus. Use a viewport-only modal screenshot so optional evidence capture does not perturb the scroll assertion. Set `preventScroll: true` on the modal's initial classification focus and return focus. Keep every existing viewport, alignment, focus, form, authorization, responsive and actual signed submission check; no domain, permission or workflow changes.

Static Python AST and JavaScript syntax checks passed; runtime rerun pending on owner's environment. Re-run the exact existing Chromium command; no remote CI, merge or deployment authorized.

### Owner-reported local Chromium rerun — 2026-12-17

The owner reported the targeted `apps.internal_ops.iw13_workspace_browser_acceptance` rerun: 1/1 passed in 27.355s, no failures/skips reported. This follows the previously reported 8/8 functional tests (3.828s) and supersedes the three 320px failures above. The corrected remote branch head was verified as `b7fbc8f5d65053697ba2dce11fd08196bd284135`; owner local checkout SHA and screenshot artifacts were not supplied. The test covers all five widths and five tabs, responsive overflow, controls/table alignment, modal geometry/scroll/focus, signed creation, native fallback and existing customer privacy journey. No independent screenshot inspection or final CI certification. Targeted local refinement validation is complete as owner-reported; broader IW14 acceptance and separate owner authorization remain pending. No production action, remote CI or merge.

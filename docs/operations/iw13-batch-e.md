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

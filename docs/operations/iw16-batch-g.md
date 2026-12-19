# IW16 Batch G — Final enterprise acceptance and launch readiness

2026-12-18. Owner authorized G.1–G.10 and final required CI on the existing
`feature/iw16-enterprise-workspace-integration` branch, starting from verified
`0c6d252613f7f0f4a8905dff301f5f26291f2e0e`. Verified dev and merge base
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`, 13 commits ahead, zero behind,
no open IW16 PR at entry. This documentation-only acceptance preparation
preserves all A–F/E.1/E.2 runtime, tests, budgets, schemas and CI definitions.
Discretionary CI freeze lifted only for required final gates. No merge, deploy,
production probes, delivery, scheduler or live workflow activation authorized.

## Local acceptance ledger (owner-reported, not independently executed)

| Scope | Passed | Runtime |
| --- | ---: | ---: |
| A navigation retest | 23/23 | 27.884s |
| B operational priorities | 48/48 | 33.978s |
| C governance | 35/35 | 29.779s |
| D continuity | 83/83 | 72.789s |
| E functional | 55/55 | 49.478s |
| F integration/security | 53/53 | 45.572s |
| F PostgreSQL scale | 1/1 | 31.718s |
| F PostgreSQL concurrency retest after fixture correction | 2/2 | 9.064s |
| E.2 governance | 26/26 | 49.696s |
| Final IW16 + IW4 Chromium retest after desktop rail correction | 3/3 | 62.194s |

The final reported command was
`python manage.py test apps.internal_ops.iw16_browser_acceptance apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput`.
The owner reported OK after the sidebar correction at the verified feature
entry candidate; local git SHA, backend/version, screenshot files and raw
IW16_SCALE/IW16_PLAN measurements were not supplied. Earlier runs refer to
earlier candidate states, may overlap and are not counts of distinct tests.
Preserve earlier failures/corrections in [E.1](iw16-batch-e1.md) and
[F](iw16-batch-f.md). These reports do not replace exact-head CI.

## G.1–G.10 acceptance matrix

| Gate | Required exact-candidate evidence | Entry state |
| --- | --- | --- |
| G.1 Functional/integration | Full existing regression and IW16 explicit integration, source links, governance, safe execution and existing IW1–15 domains | Owner targeted passes; CI pending |
| G.2 Database compatibility | PostgreSQL 18 (historical job context says 16), SQLite, clean migration graph, system check, drift check | CI pending |
| G.3 Security | Denied role/record handoffs, fresh identity, tenant/field scope, audit, independent approval and all existing security workflows; no weakened checks | CI pending |
| G.4 Browser/responsiveness | IW16/IW4 plus existing browser suites; 320/390/768/1024/1440, light/dark, focus, responsive rails, action alignment and scoped audit export | Owner 3/3; CI and screenshot review pending |
| G.5 Concurrency | Actual independent PostgreSQL connections; worker/scanner and concurrent scanner races, no double committed effect, fence/unknown outcome | Owner 2/2; CI pending |
| G.6 Performance | F exact query, p95 and growth limits, sanitized IW16_SCALE and IW16_PLAN evidence, existing historical budgets | Owner scale 1/1; CI metrics pending |
| G.7 Migration/recovery | Fresh migrations, drift, IW15 disposable historical migration rehearsal, recovery/quarantine, broker failure and restore-verifier regression | CI pending; real restore/failover not exercised |
| G.8 Required CI | All applicable workflows/jobs on exact PR head, including Production Readiness dependent checks, explicit no-skip IW16 gates and full regression; explain any genuinely inapplicable skip | Pending |
| G.9 Docs/readiness | Engineering index/status, this ledger, continuity and governance evidence routing, owners and rollout/rollback checklist | Prepared; update actual results via PR evidence |
| G.10 Risk/release decision | Exact-head evidence, unresolved risks, no-go conditions and separate owner approval for merge and production activation | Pending owner decision after acceptance |

## Required gate execution and evidence

Use the existing PR-to-dev triggers, not a new workflow or an altered test
budget. The Django workflow provides separate PostgreSQL, fast SQLite and
Chromium jobs. Explicit IW16 integration/security and full suite run in both
databases; PostgreSQL adds races and synthetic budgets; Chromium adds IW16/IW4.
All explicit IW16 steps use the existing no-skips report. Preserve artifacts
`iw16-postgres-acceptance`, `iw16-sqlite-acceptance`,
`iw16-workspace-browser` (14 days) and historical evidence. The IW15
baseline also ran Email Architecture Guard, P2 Email Security, P2 Email
Delivery, P2 Email Notification, P2 Operations Reliability, Media Worker
integration, Semantic search integration and Production Readiness; verify
actual applicability/trigger conditions and results for this PR, not by
copying earlier successful results. Legacy PR1175 rehearsal was inapplicable
to IW15; verify actual condition here. No failed, missing, stale, pending or
cancelled mandatory gate qualifies as a pass. Record exact head, run/job links,
logs, artifacts, measured budgets and verified skip reasons in the PR's
acceptance evidence, and link back here. Any code correction invalidates
earlier exact-head acceptance; rerun applicable mandatory gates.

## Operational readiness and pre-activation controls

Reuse [Batch C governance](iw16-batch-c.md), [Batch D continuity](iw16-batch-d.md),
[rollback/incident recovery](deployment-rollback-incident-recovery.md),
[backup recovery](backup-restore-recovery.md),
[database backup restore](../database-backup-restore.md), and the relevant
IW9/IW11/IW12/IW13/IW15 domain contracts. This checklist is not a new engine
or proof that production systems have been exercised.

- [ ] Engineering/release owner: review exact candidate, CI, migration
  compatibility, known risks, change approval, staged rollout and rollback;
  verify branch protection/rulesets and approval controls separately.
- [ ] Operations/database owner: verify current backup and independently
  restore a sanitized backup to an isolated PostgreSQL target, validate
  schema, tenant and media integrity; record observed RPO/RTO (existing
  targets: 24h maximum RPO pending PITR, 1h target with PITR, 4h RTO).
- [ ] Operations/engineering owner: exercise worker/broker interruption,
  reconciliation, isolated provider degradation and safe code rollback;
  confirm monitoring, incident escalation, on-call accountability and
  emergency access/revocation. Never replay unknown outcomes by assumption.
- [ ] Security/privacy owner: review access matrix, separation of duties,
  audit/retention/holds, privacy and report-cohort risks, external data
  sharing, source scope and authorized recipient policy.
- [ ] Finance owner: validate currency-specific source reconciliation and
  settlement/provider evidence before enabling any live financial workflow.
- [ ] Service owners: independently validate actual production configuration,
  credentials, provider quotas/limits, disabled-by-default activation flags,
  email/report scheduling and recipient routing. No secrets in Git.
- [ ] Release owner: explicitly approve limited production activation, define
  stop criteria, verify pre/post rollout health and reconcile any ambiguous
  claims, then separately approve wider enablement.

Accountable roles are proposed operating responsibilities; specific individuals,
signoff, exercise evidence and live environment validation are not yet assigned
or verified. Roll back via existing compatible application release procedure;
do not reverse live migrations, purge queues, destroy data or blindly resend.
Stop on unauthorized access, integrity drift, unverified recovery or missing
essential controls. Do not deploy or enable live services under Batch G.

## Remaining risks and exclusions

Synthetic warm single-threaded in-process measurements exclude cold cache,
network, real provider latency, mixed capacity and production hardware;
bounded projection does not guarantee bounded DB scan. No actual backup
restore, provider settlement, external delivery, independent monitoring
exercise, production failover or emergency access drill is certified here.
Threshold suppression is not comprehensive anonymity. Historical IW17/IW18
production-like and independent validation and rollout requirements remain.
Full dark mode redesign deferred. No new services, schema, feature activation,
production feature flag changes or merge in this acceptance preparation.

**Current decision:** authorized final acceptance in progress; not accepted,
merged, deployed or production-certified. Final evidence and release decision
must be attached to the exact PR candidate.

## Integrated CI Growth alignment regression (2026-12-18)

PR #1202 head `aa1afaa2c0f81b420601860c2b0f052b796a4f3c`, dev
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`. [Django CI run 50386564796](https://github.com/csbrotherslabs/lumispixel/actions/runs/50386564796),
[Chromium job 155453101321](https://github.com/csbrotherslabs/lumispixel/actions/runs/50386564796/job/155453101321)
failed the existing IW14 Growth overview 1440px subtest at line 88 (one test,
16.643s). Independently verified log: bottom positions 531.53125 and 532.6875,
1.15625px difference against 1px tolerance. The required CI contract also
failed; subsequent browser gates cannot certify the failed head.

Targeted source diagnosis: Growth CSS already places both visible filter
controls on the exact same explicit token-height grid row with zero margins,
fixed border-box height, and no control transition/transform. The previous
IW15 corrections are present; no source evidence justifies more offsets or
another layout rewrite. The test obtained each bounding box in separate
Playwright calls and the public stylesheet imports asynchronously loaded
Google web fonts. A font/layout update or scroll shift between those samples
can report unequal positions even for aligned controls. This is a plausible
measurement race, not a confirmed reproduction of the runner's exact timing.

Keep runtime CSS, markup, permissions and workflows unchanged. Wait for
fonts and one rendering frame (not for a successful assertion), verify both
controls are visible, and read both actual DOM border boxes synchronously
in one browser evaluation. Preserve the original 1px height requirement at
all widths and bottom requirement at 1440px, add a 1px top-edge requirement
at 1440px, and report theme/tab/width, coordinates and computed geometry on
failure. No rounding, tolerance increase, assertion retry, skipping, or
changes to the user-visible UI. Final CI must still pass the original gate;
if the same-frame positions differ, use these diagnostics to fix the actual
layout, rather than altering assertions again.

Local validation: Python source compilation and static review of the
unchanged grid/selector cascade. Full Django checkout/runtime and usable
Chromium executable not present in scratch (launch attempt failed); no
independent local browser pass or exact timing reproduction claimed. Run
`python manage.py test apps.internal_ops.iw14_browser_acceptance apps.internal_ops.iw16_browser_acceptance apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput`
locally where available. The existing PR synchronize triggers all applicable
required CI including the explicit IW14 and IW16/IW4 browser steps on the
corrected candidate. Do not reuse old check success as acceptance. No merge
or production activation authorized.

## IW4 native form regression (2026-12-18)

The corrected Growth geometry candidate `efe84b80ad8667c915f275e7ea6d870c6c64a873` passed the
[Chromium job 155462185188](https://github.com/csbrotherslabs/lumispixel/actions/runs/50388347778/job/155462185188),
including IW14 and IW16/IW4 browser coverage. In that same Django CI run,
[PostgreSQL 155462185596](https://github.com/csbrotherslabs/lumispixel/actions/runs/50388347778/job/155462185596)
and [SQLite 155462185759](https://github.com/csbrotherslabs/lumispixel/actions/runs/50388347778/job/155462185759)
each ran 53 targeted tests (14.837s and 45.366s respectively), both failing
only `InternalSidebarShellTests.test_iw4_forms_keep_native_submission_and_required_controls`.
The [required CI contract](https://github.com/csbrotherslabs/lumispixel/actions/runs/50388347571/job/155459305818)
also failed. Dependent races, scale and full regression steps were skipped;
the candidate was not accepted.

Root cause: the IW4 test expected the literal string
`name="reason" rows="5" required`. The accepted IW16 approval request layout
uses a labeled required textarea with three visible rows and a 4000-character
limit. Presentation and attribute order are not submission contracts.
Keep the approval/audit templates, CSS, views, authorization, server-side
validation and workflows unchanged. Scope parsed HTML attributes to the one
form containing the reason control; verify native POST, CSRF hidden input
with value, required editable named textarea (4000), labeled required title
(180), absence of validation bypass on the form, and enabled native submit.
Preserve existing shared-form and audit-export checks. No test disabled,
tolerance relaxed, or gate changed.

Targeted local evidence: Python compilation passed; 12/12 isolated checks
using the exact changed test method and checked-in approval template with a
synthetic CSRF token passed (current markup, changed rows/order, and ten
negative mutations). These are not rendered Django integration tests; the
scratch environment lacks the full checkout and Django. The exact native
form test should be executed under `config.settings_test` on both database
backends by the existing required CI. The authorized PR synchronize reruns
all applicable CI on the new candidate. Acceptance remains pending exact-head
success; no merge, production activation or external delivery.

## Full-suite Command Center legacy copy regression (2026-12-18)

Candidate `17f235c65f950f5ff8c3cef4b1ae0fea5b880163`: [Django CI 50398769904](https://github.com/csbrotherslabs/lumispixel/actions/runs/50398769904)
passed the IW4 native form correction in both targeted IW16 database steps,
the PostgreSQL recovery races and integrated synthetic performance budgets,
and [Chromium](https://github.com/csbrotherslabs/lumispixel/actions/runs/50398769904/job/155495477289).
The two full suites then failed only the same two tests in
`apps.internal_ops.tests.InternalWorkspaceTests`:
`test_command_center_shows_workspace_modules_and_activity_metric` and
`test_superuser_without_employee_profile_can_open_internal_workspace`.
[PostgreSQL](https://github.com/csbrotherslabs/lumispixel/actions/runs/50398769904/job/155495476771)
ran 2399 tests in 841.493s (2 failures, 97 skipped);
[SQLite](https://github.com/csbrotherslabs/lumispixel/actions/runs/50398769904/job/155495477532)
ran 2399 in 1926.202s (2 failures, 123 skipped, owner-supplied log).
[Required CI Contract](https://github.com/csbrotherslabs/lumispixel/actions/runs/50398770098/job/155495478503)
failed. No full-suite acceptance yet.

Root cause: Batch E intentionally removed redundant greeting/static access
copy. The legacy tests still expected "Workspace access", "Access active",
"Internal access controls active", "Executive administration" and "Full
internal workspace access". The supplied rendered responses and current
dashboard, navigation and actor policy show the actual identities and
authorized module shortcuts, real activity today and administrator-only
governance navigation. No production defect in these access paths was
demonstrated by the failures.

Keep existing runtime templates, access policy, data scope and UI. Replace
the obsolete text assertions with explicit support module and link checks,
denied destinations, employee identity, real activity count and persisted
actor/user audit evidence, absence of administrator-only governance and
direct 403 with no success audit. Check the profile-free superuser's actual
identity, full registered module access, administrator governance link
and direct GET, and null-actor superuser audit evidence. Preserve all other
entry/role-revocation/department and denied-access tests.
Add the entire InternalWorkspaceTests class to both existing targeted IW16
database regression steps, so these contracts are exercised before the
expensive full suites; existing steps, skip policies and required gates
remain unchanged.

Targeted scratch checks: Python compilation and workflow YAML parsing passed.
Parsed the two supplied rendered HTML responses: support seven authorized
quick links, no denied module or governance URL; admin fourteen quick links
and governance link; both show correct identity and activity today = 1.
These are historical rendered-evidence checks, not a new Django run.
No local checkout/Django runtime available. Final CI must pass on the
corrected candidate; no merge, deployment or production activation.

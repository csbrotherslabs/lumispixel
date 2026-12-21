# IW7 — Employee & Department Management: final acceptance and handoff

## Release candidate status (2026-12-14)

Owner approved the final visual direction after IW7.12.1, including the equal-height command-center card correction at 102e613. This is manual visual acceptance, not a fresh automated browser pass, and does not establish separate mobile or populated-state visual signoff.

Base: dev bf0680e1836acd8c431ef52bc16539b52d19cdf7 (IW6 merge).
Candidate implementation: 102e61335313c7391c17871a974278d5ce7f8e40, followed by this handoff-only commit. No merge or production deployment authorized.

| Phase | Scope | Evidence |
| --- | --- | --- |
| IW7.1 | Repository audit and implementation plan | Completed |
| IW7.2–4 | Command center, directory, 360 profile | Owner log: 20 tests OK, 27.201s |
| IW7.5–7 | Department and role administration, reporting hierarchy | Owner log: 32 tests OK, 27.245s |
| IW7.8–11 | Onboarding, governed lifecycle, accountability, security | Owner log: 67 tests OK, 65.340s |
| IW7.12 / 12.1 | Responsive UI, keyboard and premium refinements | Owner-approved visual direction. Initial browser run: 2 initialization errors (Django synchronous session creation inside Playwright); corrected in a36aa1d. Corrected/final browser results not yet supplied. |
| IW7.13 | Final regression, documentation, required CI contract, merge authorization | Handoff prepared; automated and CI evidence pending |

Previous functional passes total 119 executions (119.786s), including repeated tests. They are not 119 distinct tests and do not certify the final candidate. No performance or comprehensive accessibility certification is claimed.

## Scope and operational contracts

- Employee command center uses scope-safe live aggregates and original drilldowns. Employment, eligibility, secure setup, acknowledgement and delivery evidence are distinct; exception counts may overlap.
- Employee directory uses existing signed keyset windows, scoped filters and safe projections. 360 profile exposes private access evidence only to authorized viewers. Organization navigation is branch-by-branch, not an unbounded recursive chart.
- HR/Executive personnel authority remains governed by the existing capability registry. Department leadership does not grant permissions. System department codes/status and executive role definitions are protected. Ordinary role definitions cannot create arbitrary grants. Raw trusted superuser maintenance is a bootstrap/repair boundary, not a substitute for routine governed operations.
- Ordinary provisioning links or creates the shared user account; initial employee status remains active. Privileged assignments require a subsequent approved access request. Invitation supersession, encryption, recovery and purging use existing notification architecture. A sent email is not proof of receipt or acceptance. Existing records without acknowledgement/setup timestamps remain unknown; no inferred backfill.
- To change employee status or assignment, use the dedicated employee access request. Independent Executive review and a separate authorized executor are required. Creation/review evidence and current target/destination state are revalidated, dependencies cleared and audit committed transactionally. Self-change and administrative/staff targets are denied. Offboarding retains historical assignment and does not silently reassign reports, leadership or tickets. Withdraw stale requests and submit new ones. No emergency bypass.
- Execution revokes existing shared authenticated sessions and current invitation eligibility; customer/photographer account status remains unchanged. Users may need to sign in again or obtain a new invitation. In-flight requests, public links and externally sent messages cannot be recalled. Activity is limited to authorized audit and operational records; dashboard access is not continuous employee surveillance.
- Existing customer lifecycle, ticketing and governance share the provisioning coordination lock. Keep Executive system department present. No new worker, scheduler, feature flag or external dependency.
- Shared workspace design tokens, native advanced filter disclosure, visible focus, equal-height paired desktop panels and independent scroll regions. Mobile tables retain all columns. Intrinsic table overflow can exceed the container-width hint threshold for unusual content.

## Schema and deployment safety

New additive internal_ops migrations: 0018_iw7_department_leader (nullable leader FK) and 0019_iw7_employee_lifecycle (nullable acknowledgement/setup timestamps and access_revision default zero). No legacy evidence backfill. Deployment procedure after explicit authorization: review migration plan against intended environment; back up database using normal release procedures; run forward migrations before serving the new code; perform normal static asset build/collectstatic and service health checks. Verify system departments, ordinary provisioning and governed access workflow with synthetic/nonproduction records first. Do not exercise lifecycle mutations or send real invitations in production as a test.

Prefer forward fixes or a compatible code rollback with additive columns retained. Reversing 0018/0019 removes leadership and evidence/revision data; do not reverse them as an automatic rollback. Do not roll back to the old direct-edit access path without reviewing security implications. Session invalidation and sent mail are not reversible by code rollback.

## Final local acceptance — one consolidated run

From the feature branch in Windows CMD, with existing local PostgreSQL test configuration and Playwright Chromium. The database used by the tests must be isolated; do not run migration commands against a deployed database as a validation shortcut.

```cmd
git switch feat/iw7-employee-department-management
git pull --ff-only origin feat/iw7-employee-department-management
git rev-parse --short HEAD
(python manage.py check --settings=config.settings_test && python manage.py makemigrations --check --dry-run --settings=config.settings_test && python manage.py test apps.internal_ops apps.internal_ops.iw610_concurrency_acceptance apps.internal_ops.iw7_browser_acceptance --settings=config.settings_test --noinput --verbosity 2) > iw7-final-acceptance.log 2>&1
type iw7-final-acceptance.log
```

The standard Internal Workspace discovery includes IW7 functional, organization and lifecycle tests including PostgreSQL-specific classes. The two non-discovery modules are explicitly included: affected customer lifecycle concurrency and the two final IW7 browser tests. Browser coverage includes 19 routes, desktop/tablet/mobile, all retained table columns, filter persistence, branch navigation, capability disclosure, alignment when either panel grows, scoped onboarding, approval controls and no-JS fallback. No separate full-scale performance campaign or repeated functional batch runs. Require zero failures/errors, both IW7 browser methods actually run and pass, all three affected PostgreSQL concurrency methods actually run and pass, no migration drift, and explain any other legitimate skips. Correct only affected tests/behavior if needed. The existing full-repository CI regression provides broader cross-app coverage; it does not discover the explicitly named IW7 browser module automatically, so local browser acceptance is required.

## Existing required CI contract

No workflow or branch protection changes. PR against dev must satisfy all existing mandatory checks for the integrated candidate:
- Django tests (fast SQLite feedback)
- PostgreSQL 16 first-class test suite (existing check name; actual service and version check are PostgreSQL 18)
- P3 Playwright Chromium golden paths
- Health, recovery and production contracts
- PostgreSQL migration and restore gate
- Media Worker contracts
- guard
- semantic-contracts
- Required CI Contract (aggregates the mandatory integration gates)

Verify the latest attempt of each gate for this PR/head/base. No skipped or failed mandatory check is accepted as green. CI is not a substitute for the explicit local IW7 browser suite. Record final log, current SHA, CI result and owner merge approval before closure. Do not merge or deploy without explicit authorization.

## Reference documents

IW7_BATCH_A.md, IW7_BATCH_B.md, IW7_BATCH_C.md, IW7_BATCH_D.md, IW7_12_1_REFINEMENT.md.

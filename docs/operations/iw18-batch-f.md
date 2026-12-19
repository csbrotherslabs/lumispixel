# IW18 Batch F — Integrated enterprise business continuity and functional regression qualification

2026-12-19. Owner authorized progression on existing feature branch. Entry HEAD 2fc321867353f9e9f4a9e8fa5ed387dcd1e18ab9; dev 40711a6d2886ab4fb658991c3f8b49bd5fa1fd7e; no active IW18 PR. Owner confirmed during C that isolated staging is unavailable; repository-level work only. No merge, activation, remote CI, provider calls, schema changes, or UI redesign. Prior A–E outstanding mandatory release gates remain in force.

## F.1–F.8 consolidated qualification map

| Subtask | Existing authority and repository work | Current disposition |
|---|---|---|
| F.1 Enterprise integrated workflows | IW16 priorities, controls, navigation; IW5 metrics; IW6–8 privacy/employee/support; IW13 governance, IW14 growth; explicit route audit | Source reviewed; current exact-head app regression pending |
| F.2 Authorization and isolation | IW17 literal capability/route matrix, IW16 fresh actor, record scope, B.1 auth contracts; new dual employee/customer same-session revocation test | New test compiled, application execution pending |
| F.3 Photographer/client journeys | Existing critical gallery workflows, studio role browser, photographer-to-client delivery, permission matrix and mobile gallery designs; new private gallery/report boundary test | New test compiled; golden path/browser execution pending |
| F.4 Financial integrity | Existing IW9 reconciliation and exact currency/owner grain, IW10 resource/credit/storage, IW15 financial projections | Existing executable tests retained; exact-head financial regression pending; live ledger/provider reconciliation separate |
| F.5 Automation, email and worker continuity | IW12 durable admissions/claim fences, ambiguity/receipt, IW16 races, IW11 incident policies, D/E recovery/alert tooling; new report admitted before revoke, no export/replay and no provider delivery | Existing recovery controls retained, new test compiled, actual application and provider proof pending |
| F.6 Reporting accuracy | Existing definition/source scope, snapshot/decimal, private artifacts, owner revalidation, render formats and export neutralization; new real CSV idempotency + scoped download/notification/audit | Application execution pending; production generation/distribution remain inactive |
| F.7 Responsive/accessibility | Existing IW4/8/10–16 Chromium, client mobile and studio journeys, existing shared design system and 320/390/768/1024/1440 viewport contracts | No UI change; actual exact-head browser/responsive/theme/accessibility evidence pending |
| F.8 Final acceptance preparation | Static routing audit, regression tests for route classification and existing required-CI definition audit; next decision G | 45 representative routes audited, 5/5 static tests pass; CI frozen |

Read [IW16 G](iw16-batch-g.md) and [IW17 G](iw17-batch-g.md) for previous exact candidate acceptance and scope limitations. Earlier A–E test results are historical or scratch scoped only, not current production verification. Prior performance 12-user p95 breach and missing provider/staging proof remain open.

## F.2/F.3/F.5/F.6 — New cross-product application regression

apps.internal_ops.test_iw18_business_continuity.CrossProductContinuityTests uses real existing models, service methods and Django test client. Two tests share a synthetic photographer, separately invited customer with an executive employee role, separate superuser and private gallery/photo; existing disposable DB guard before fixture creation and local temporary media storage, synthetic bytes, never external delivery. No new product, permission, auth, financial or report contracts.

- Same active client session initially enters internal dashboard/reporting, views invited gallery and favorites a photo; admits a report under existing executive generate permission. Revoke only employee role in persisted database without relogin. Dashboard, reporting, growth and billing deny; independent admin dashboard remains usable. Execute pending report, require access_denied, no private artifact and no further due replay. Legitimate client gallery access/comment continues in the same session; gallery comment permission revocation then denies further mutation and no unauthorized comment is persisted.
- Separate superuser admits actual CSV report twice with same token (one request), executes real renderer once, verifies one completed run/artifact and one existing owner-only in-app notification (no new email intent/delivery). HTTP authorized owner download equals persisted artifact bytes, private no-store/nosniff, one audit. Invited executive/client, photographer and anonymous cannot obtain other owner's report even with URL; no additional download audit. Superuser not invited cannot use private gallery token or favoriting endpoint; no analytics side effect, rightful recipient still sees gallery.

These are deliberate composed scenarios, not replacement tests for all domain workflows. Existing granular tests cover CSRF, cross-gallery token isolation, ledger currency/amount/reconciliation, scheduler/worker fencing, file and source authorization, browser/mobile and recovery. Role revocation is a synthetic DB mutation to exercise fresh authorization, not a new employee governance action. Report services use dedicated isolated settings only; no production activation. No safety thresholds or assertions weakened. Both new tests need a real application run; compile/source inspection is not evidence they passed.

## F.8 — Static acceptance-routing audit

scripts/verify_iw18_continuity_contract.py provides a deliberately representative routing manifest (45 source test modules; not the exhaustive suite). 29 have explicit existing django-tests.yml references, 10 are normal discovery modules including the new cross-product tests, 6 are non-discovered supplemental local acceptance modules. Verify source path exists, parses and contains test definition, duplicate/invalid route classification and explicit workflow marker. config.test_iw18_continuity_contract adds five stdlib checks including actual repository path/marker review, missing route, missing test definition, missing explicit workflow reference, and duplicate/classification rejection. Existing workflows and scripts/verify_required_ci_contract.py unchanged. Static textual markers prove routing presence only, not executed/passed/skipped tests, correct event triggers or effective protected branches. Full existing suites and mandatory jobs are authoritative; no weakening or new CI workflow.

Verified against exact entry SHA source files and proposed new modules in scratch (targeted fetch, no full checkout). Actual static result ci_explicit=29, discovery=10, explicit_local=6. Existing required CI definition audit passed against the five fetched unchanged workflows. 5/5 routing tests passed in 0.080s; three new Python files compile. No Django, PostgreSQL or browser application execution in scratch. No claim of 45 passing test modules or full functional acceptance.

Owner targeted local acceptance from existing feature branch and isolated config.settings_test (Windows CMD):

    git branch --show-current
    git pull --ff-only
    git rev-parse HEAD
    python manage.py test apps.internal_ops.test_iw18_business_continuity config.test_iw18_continuity_contract --settings=config.settings_test --noinput
    python scripts/verify_iw18_continuity_contract.py
    python scripts/verify_required_ci_contract.py

Expected 7 focused executions (2 new application + 5 static). Five static already independently exercised; exact local SHA/backend and summary required, no unrelated repeat of prior batches during F. On any failure, retain output, fix root cause without weakening contracts, rerun affected tests. A full application/browser acceptance gate still awaits G explicit authorization. No CI dispatch, no PR.

## G preparation — exact candidate qualification, no waiver

After separate owner authorization, verify final integrated head/base (dev may advance), branch rules and actual diff. Existing workflows: Django SQLite, PostgreSQL 18, Chromium golden paths, P2 health/recovery, migration/restore, Media Worker, email/security, semantic and applicable path-conditioned jobs; required CI guard must pass on exact candidate. Capture exact run/job/latest-attempt and disposition of every skipped/missing/cancelled gate. Historical PR1175 branch-specific skip not evidence of actual upgrade; confirm actual deployed SHA/migration graph and provider rehearsal (D). Do not claim final CI pass based on this static audit. No PR during F freeze.

Supplemental acceptance routes intentionally not automatically discovered:
- B.1 explicit real Redis limiter acceptance (isolated loopback disposable Redis, no shared production mode), existing full HTTP auth suite in usual discovery. Actual shared Gunicorn login/ingress/provider evidence still required.
- C explicit Linux Gunicorn launcher/application PostgreSQL qualification, unchanged budgets/sample coverage, stage recovery and perf disposition. Windows can run pure checks, Linux/isolated environment required; actual capacity not established. Prior IW17 diagnostic evidence not a waiver; use canonical C profile rather than indiscriminate repeating historical benchmark passes.
- D explicit IW17 recovery and synthetic archive/restore on disposable test PostgreSQL and matching CLI tools. Actual provider PITR, worker/media recovery, source upgrade and rollback evidence mandatory; retain new restore guard tests and operator-local procedure, no real backup on test runner.
- E explicit standalone TLS loopback acceptance, existing collector/alert tests plus actual independent host/relay/dead-man receipt expiry and recovery. No simulated production monitoring state.

For all supplemental commands and prerequisites see [B.1](iw18-batch-b1.md), [C](iw18-batch-c.md), [D](iw18-batch-d.md), [E](iw18-batch-e.md). Record exact candidate, commands, backend, sample/time/skip reason, evidence reference and impact. Prior local scratch evidence may be carried forward only with exact provenance/relevance and documented reviewer assessment; actual required final acceptance must not be silently replaced by old or static evidence. Tests that need unavailable isolated environment remain blocked. No unauthorized test or provisioning.

INT-01 HIST/OPEN pending real cross-product test execution and integrated exact-candidate/browser results; CI-01 OPEN pending G authorization. GOV-01/02, SEC-01/02/03, PERF-01/02, DR-01/02, MIG-01/02, OBS-01, OPS-01 all retain prior statuses. Existing release gate approval does not imply actual deployment approval. Owner review F checkpoint and targeted test output before proceeding to G. No production certification or merge; H remains operational handover and separate release decisions.

## F owner local acceptance checkpoint (G entry)

Owner reported 7 tests in 2.775s, OK, test database destroyed. Exact local SHA/backend and detailed output not supplied. This is owner-reported targeted Batch F acceptance, not independently executed or full integrated CI. Owner continued to G and explicitly authorized final required PR CI only; see [G](iw18-batch-g.md). All mandatory release gates remain in effect.

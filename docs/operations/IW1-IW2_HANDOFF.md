# IW1 conditional handoff / IW2.1 entry policy

Owner requested proceeding with upgrades rather than completing additional manual diagnostic runs. IW1 is accepted for implementation, not fully runtime-certified.

Reported local checks: 100 internal tests and 22 shared performance tests passed; no migration changes. Browser fetch benchmark: 78/78 HTTP 200 across 13 list/dashboard routes. Server profiling is partial. Do not treat the HTTP baseline as LCP, p95 or production throughput. Remaining detail routes, query growth, runtime authorization and browser measurements move into IW2/IW3/UI validation. Preserve security checks and CI; no deployment or merge authorization.

## IW2.1 scope
Centralize entry eligibility in internal_ops/access.py; require active user, employee, role, department and consistent organizational assignment for ordinary employees. Company-wide roles may have no role department, but the employee must have an active department. Keep the existing active-superuser administrative route. Apply the same eligibility predicate to support. Join role and department in the existing GET/HEAD employee snapshot to avoid extra lazy lookups there.

This is entry authorization only. It does not solve module permissions, approval execution, employee provisioning or escalation, or all record scopes. Existing invitation/provisioning rules are not changed by this slice; address those before release. Existing employees with missing/inactive/inconsistent assignments will no longer enter the internal workspace. Before release, an authorized administrator must inventory such employees in the intended environment and verify approved roles/departments. Never auto-assign privileged roles. Maintain an active superuser recovery path. No schema change or data migration in this slice.

## IW2.1 validation
Owner reported 25/25 focused tests passed (29.706 seconds). Full regression remains pending.

## Validation commands
Windows activated environment, isolated loopback PostgreSQL:
```cmd
python manage.py test apps.internal_ops.tests apps.internal_ops.tests_employees --settings=config.settings_test --noinput
python manage.py test apps.internal_ops apps.core.test_ip2_shared_performance --settings=config.settings_test --noinput
python manage.py makemigrations --check --dry-run --settings=config.settings_test
```
Review role-less employee provisioning/invitation behavior and cross-workspace navigation before merge. No production test or mutation.


## IW2.2 capability foundation
Eleven named capabilities centralize existing employee-management, support-manager, automation and email rules. Unknown capabilities deny even superusers. Automation/email remain active-superuser only; the existing executive department/role employee-management rules are retained pending IW2.4 privilege escalation changes. No ordinary employee is granted automation/email access. Other module entry and record scopes are still pending IW2.3.

New system action policy (proposed for owner review): Engineering and eligible executive staff can run all checks; support staff may manage support.* alerts, Engineering platform.* alerts, eligible executive staff and active superusers all alerts. Unknown alert namespaces are denied to ordinary teams. The monitor remains readable by eligible employees pending read-scope review; action buttons and POST authorization use the same policy. Alert mutation and audit write share a transaction, with a row lock on the manually changed alert. The periodic monitoring writer still needs concurrency review.

New tests are unexecuted. Run in isolated PostgreSQL:
```cmd
python manage.py test apps.internal_ops.test_capabilities apps.internal_ops.tests_system_monitoring apps.internal_ops.tests_employees apps.internal_ops.test_email_operations_gate apps.internal_ops.tests_support_hc5 --settings=config.settings_test --noinput
```
Consolidate full internal, shared performance and cross-app regression before approval. No schema changes.

### IW2.2 correction: HC5 record concealment
Owner reported 37/38 focused tests passed (63.902 seconds), one failure: revoked specialist detail returned 403 instead of HC5's established 404. Do not relax entry eligibility or change the original expected 404. Opt in to concealment on the ticket detail decorator only: an otherwise active employee with revoked/missing/inconsistent organizational assignment receives 404 before record lookup; nonemployees/suspended employees retain 403, anonymous requests retain login redirect. All workspace lists/dashboard retain 403. Added two tests for GET/POST denial on existing and nonexistent references, no comments/audit writes, and authentication boundaries. Re-run focused suite (now 40 tests expected), then full regression. Correction not yet executed.

## IW2.3A — customer and resource module boundaries
Owner reported corrected IW2.2 focused suite **40/40 passed (71.728 seconds)**. Proposed departmental gates: Customer Support customer directory/detail; AI Operations AI and storage; Engineering storage; Finance AI and billing; active executive role/department and active superuser all four. Unknown teams receive none of these modules. Existing pages bundle customer/workspace identity, usage, balances and plan information, so granting a module grants its existing data scope; granular field masking follows IW2.6. Finance needs AI ledger/control for approval execution; storage access includes existing workspace balances. No additional automation/email access. Direct resource request POSTs require the matching module capability; domain execution retains its existing separate executor checks. Sidebar and dashboard use the same module map. Generic approval submission, approval record scope, employee escalation, audit scope and System Monitor read visibility remain open; do not claim full isolation. No migration. Tests not yet run. Five new module tests plus modified dashboard, resource and capability assertions.

```cmd
python manage.py test apps.internal_ops.test_module_access apps.internal_ops.test_capabilities apps.internal_ops.tests apps.internal_ops.tests_customer_operations apps.internal_ops.tests_resource_operations --settings=config.settings_test --noinput
```

## IW2.3B — approval record scope
Owner reported IW2.3A **37/37 passed (49.379 seconds)**. New explicit approval.read_all capability for executive and active superuser. Ordinary staff see own approvals (authoritative requester_user, legacy employee fallback only when null), active assigned approver department, plus typed photographer resource records needed by Finance/AI Operations. Scope applies to queue rows/search/counts, approval detail and POST, resource approval panels and execution-control lookup. Unrelated record references return 404. Scope approval-linked audit entries in existing audit list/detail/export and dashboard; known domain audit actions require linked reference. Notifications only dispatched to recipients who can currently view the approval. Review eligibility uses centralized active assignment check. Read access does not authorize review or execution. Existing generic approval creation and mark-executed vulnerabilities remain for IW2.5; nonapproval audit scope, employee record scoping, system read scope and field masking remain pending. New tests not yet run. No migrations.

```cmd
python manage.py test apps.internal_ops.test_approval_scope apps.internal_ops.tests_governance apps.internal_ops.tests_resource_operations apps.internal_ops.test_module_access apps.internal_ops.test_capabilities apps.internal_ops.tests_support_hc5 --settings=config.settings_test --noinput
```

## IW2.3C — personnel and system record scopes
Owner reported IW2.3B **41/41 passed (76.596 seconds)**. Ordinary eligible employees retain a company directory limited to active consistent assignments and contact/reporting information; private hire/access details are displayed only for self or personnel managers. HR/executive/superusers retain personnel records including inactive profiles and audit histories. Employee detail and direct reports use the scoped directory. System Monitor is limited to support (support.*), Engineering (platform.*), executive/superusers (all); other departments denied and navigation hidden. Lists and counts share the same scope; cross-scope action lookups return 404; Engineering still runs the existing full check routine but receives platform results only. Executive system summaries may include automation counts but automation/email endpoints remain superuser-only. Employee/system audit entries scoped across existing audit surfaces, new system notifications require eligibility and visibility. Other audit categories, prior notifications, aggregate organization dashboard counts, employee provisioning and full field-level projection remain pending. Proposed policy for owner review; no schema changes. Six new regression tests. Tests not yet run.

```cmd
python manage.py test apps.internal_ops.test_record_scope apps.internal_ops.tests_employees apps.internal_ops.tests_system_monitoring apps.internal_ops.tests apps.internal_ops.test_module_access apps.internal_ops.test_approval_scope apps.internal_ops.tests_governance --settings=config.settings_test --noinput
```

## IW2.4A — provisioning and invitation eligibility
Owner reported IW2.3C **63/63 passed (87.026 seconds)**. Active create/update requires active matching department and role; direct services recheck fresh actor, target privilege, sign-in eligibility and manager graph. HR cannot assign or manage HR/Executive privileges or staff/superuser targets; Executive can manage HR/Executive personnel but only superuser can manage administrative Django accounts. Self edits denied in management workflow. Workspace create/update serialize via seeded Executive department lock to prevent concurrent cooperating hierarchy changes; graph traversal rejects cycles. Invitations check full eligibility before intent, queue and worker dispatch, recheck request actor/target when provided. Trusted request=None path retained for internal callers. Django personnel admin restricted to active superuser (trusted bootstrap/repair still bypasses workspace service). No migration. Existing account linkage, token generation and email delivery lifecycle retained; no new invite-acceptance workflow. Before release inventory roleless accounts and review any other admin/command writers, existing-account linking policy, historical invite links and concurrency. Eight new service/view tests plus two invite revocation tests. Tests unexecuted.

```cmd
python manage.py test apps.internal_ops.test_employee_security apps.internal_ops.tests_employees apps.internal_ops.test_employee_invitation_lifecycle apps.internal_ops.test_record_scope apps.notifications.test_email_lifecycle apps.accounts.test_password_recovery --settings=config.settings_test --noinput
```

## IW2.4B — purpose-bound employee password setup
Owner reported IW2.4A **39/39 passed (33.080 seconds)**. New setup links use a separate signed 24-hour token tied to employee/account/assignment state, delivery event and current supersession pointer. Redemption requires eligible employee, unusable password, matching recipient and current unexpired sent/sending/uncertain delivery. Survives normal sensitive payload purge. POST locks employee/user and rechecks token; password setup invalidates the link and does not authenticate the session. General recovery refuses unusable-password accounts (legacy setup links require fresh invitation). Existing-account linking requires verified email, usable password and eligible sign-in. Django User admin is restricted to active superusers. Existing verified accounts still receive immediate employee access as before; separate acceptance is not implemented. Trusted superuser/bootstrap writers remain outside workspace locking; historical role/department toggles without timestamp updates are not guaranteed to invalidate links once eligibility is restored. Concurrent and provider acceptance tests remain outstanding. No migrations. Seven new tests; not executed. Release note: resend unused legacy setup links after deployment; no automatic production changes.

```cmd
python manage.py test apps.internal_ops.test_employee_setup apps.internal_ops.test_employee_invitation_lifecycle apps.internal_ops.test_employee_security apps.internal_ops.tests_employees apps.accounts.test_password_recovery apps.notifications.test_email_lifecycle --settings=config.settings_test --noinput
```

### IW2.4B.1 — delegated staff regression fixture correction
Owner reported 39/40 tests passed (31.407 seconds); one fixture raised ValueError before reaching the admin authorization assertion because UserManager.create_user prohibits is_staff=True. Corrected only the test fixture: create an ordinary account, simulate explicitly delegated/legacy staff state in the isolated test database, and assert staff/non-superuser and change_user permission before checking the 403. No production account policy or implementation changes. Rerun the same 40-test suite; correction not yet executed.

## IW2.5A — execution integrity
Owner reported corrected IW2.4B **40/40 passed (31.775 seconds)**. Remove generic mark-executed POST and manual UI. Legacy finalizer fails closed. Only implemented AI credit and managed plan services complete approvals after domain mutation and audit in one transaction. Other approved action kinds stay approved until a dedicated executor exists. Execution rechecks fresh identity, different requester/reviewer, recorded review, target type, allowed operating department, Finance routing and note. Existing two-person control allows reviewer to execute; no third independent actor requirement. Reject invalid credit payload, overflow, underclassified large grants, conflicting ledger entries, stale previous plan and provider-managed subscription overrides. No schema changes. Six new tests, prior generic execution test deliberately reverses insecure assertion. Creation/routing validation and reviewer provenance hardening are IW2.5B; legacy approvals may require replacement; concurrent acceptance pending. Tests not executed.

```cmd
python manage.py test apps.internal_ops.tests_resource_operations apps.internal_ops.tests_governance apps.internal_ops.test_approval_scope apps.internal_ops.test_module_access apps.internal_ops.test_capabilities --settings=config.settings_test --noinput
```

## IW2.5B — approval validation and review evidence
Owner reported IW2.5A **36/36 passed (59.386 seconds)**. Typed resource creation requires fresh eligible requester with relevant capability, valid photographer, active Finance routing, strict payload and minimum risk (medium AI grants below 10,000; high at/above 10,000 and managed plans). Generic UI rejects typed resource kinds. Sensitive review-only account/employee/export kinds require high/critical risk and Executive review; OTHER remains review-only with chosen active department. Review/cancellation reload actor; approval validates current requester and request contract; approved audit includes digest and review timestamp. Domain execution requires matching review evidence and active Finance. Existing approved resources lacking digest need replacement review/request, not automatic backfill. Two-person control retained; no migration. Existing generic OTHER remains flexible but cannot execute. Six new validation tests and two execution evidence tests; fixtures updated to reflect the new contract. No concurrent acceptance yet. Tests not run.

```cmd
python manage.py test apps.internal_ops.test_approval_validation apps.internal_ops.tests_resource_operations apps.internal_ops.tests_governance apps.internal_ops.test_approval_scope apps.internal_ops.test_module_access apps.internal_ops.test_capabilities --settings=config.settings_test --noinput
```

## IW2.6A — customer and resource data minimization
Owner reported IW2.5B **44/44 passed (66.625 seconds)**. AI and storage operational rows now use purpose-specific projections, workspace/gallery/ledger IDs instead of customer emails, studio names, private gallery names or arbitrary ledger source references. Raw worker errors replaced by a fixed failure label, removed from searchable fields. Resource search limited to identifiers and AI task/status. AI and storage workspace selectors no longer provision subscriptions/usage on GET or retrieve the other domain's metrics; missing usage is displayed as unavailable, not zero. Execution-control display uses a workspace ID and only the relevant domain balance or plan. New AI request titles use IDs. Customer support keeps necessary contact and account/usage information, Executive/superuser private-read capability controls marketing preference and last workspace display. Customer access audit no longer duplicates email; customer history restricted to scoped customer-view events with fixed display label. Billing retains existing authorized contact/plan display. Existing approval reasons/titles and general audit metadata may contain free text; notification, system, approval, audit and email metadata review continues in IW2.6B/IW2.7. Customer and billing templates still receive ORM objects; no claim of complete projection or de-identification. No schema changes. Tests unexecuted.

Six new projection tests cover private marker exclusion, safe search, missing-record read behavior, contact visibility and audit minimization. Existing gallery ownership consistency filter retained. Validation:

```cmd
python manage.py test apps.internal_ops.test_data_projection apps.internal_ops.tests_customer_operations apps.internal_ops.tests_resource_operations apps.internal_ops.test_module_access apps.internal_ops.test_capabilities apps.internal_ops.test_approval_scope --settings=config.settings_test --noinput
```

## IW2.6B — historical notification scope and diagnostic minimization
Owner reported IW2.6A **41/41 passed (57.155 seconds)**. Shared notification selector requires current record-level visibility for internal approval, support and system notices; unknown internal notifications fail closed. Inbox, preview, read/dismiss, mark-all, and unread navigation counts share scope; customer notices remain recipient-owned. Internal display uses fixed text and canonical links rather than historical stored message/title/action metadata. New approval/system notices are generic. Public navigation snapshot counts ordinary notices in the existing subquery and recomputes scoped counts for employees/admins; internal snapshot no longer caches raw count. Protected internal responses and inbox receive no-store headers. System alerts projected into fixed diagnostic labels plus safe numeric support metrics, dependency log messages no longer include raw provider tracebacks. Email/automation templates suppress arbitrary error strings; underlying admin-only ORM objects and stored diagnostics remain for trusted maintenance. Notification Django admin restricted to active superusers. No schema change. Existing sent mail cannot be recalled; pending internal support email eligibility and historic logs/storage retention, other audit categories and free-text approvals remain to review. Tests pending.

Seven new regression tests cover scoped inbox/preview/action/count behavior, former employees, public/internal navigation snapshots, system projections and email diagnostic display. Prior record-scope test now asserts projected dictionary identifiers. Shared performance cache unit tests mock the new selector while preserving request-local behavior. No database migration. Run:

```cmd
python manage.py test apps.internal_ops.test_notification_visibility apps.internal_ops.test_record_scope apps.internal_ops.tests_system_monitoring apps.internal_ops.test_email_operations_gate apps.internal_ops.tests_governance apps.internal_ops.tests_support_hc5 apps.notifications.tests apps.notifications.test_preview apps.core.test_ip2_shared_performance --settings=config.settings_test --noinput
```

## IW2.7 — audit authorization, display and export controls
Owner reported IW2.6B **73/73 passed (97.100 seconds)**. Audit visibility now requires recognized action/category/target contract and relevant capability, with existing approval/employee/system/support scopes retained. Unknown records are administrator-only in the protected raw admin surface and unclassified in projected workspace display. Ordinary access events restricted to self; Executive sees access events and approved domain scope, not superuser-only automation/email events. Audit list/detail/dashboard/approval and employee timelines use fixed summaries, actor record IDs and allowlisted scalar operational metadata; raw evidence remains stored. Search no longer probes hidden reason/summary/email. New audit.export capability restricted to Executive/superuser. Export requires POST/CSRF, explicit reason, scoped filters, deterministic cap of 5,000 rows, count/truncation evidence and formula neutralization. Raw ApprovalRequest/SystemAlert/InternalAuditEvent Django admin restricted to active superusers and remains read-only. Existing audit records are not rewritten. Eligible support assignee selector now uses existing consistent assignment predicate. No schema changes. Application authorization is not database-level append-only enforcement; DB operators and raw ORM writers remain trusted, and retention/deletion/tamper-evidence policy remains future work. Tests pending.

Eight new security tests cover audit visibility, hidden-field search, export permissions/POST/CSRF/reason, actual row evidence, formula neutralization, truncation, evidence-write failure and raw administration. Earlier tests now assert permitted projected labels rather than raw text, and export requires the new capability. Validation:

```cmd
python manage.py test apps.internal_ops.test_audit_security apps.internal_ops.tests_governance apps.internal_ops.test_approval_scope apps.internal_ops.test_record_scope apps.internal_ops.tests_customer_operations apps.internal_ops.test_data_projection apps.internal_ops.tests_support_hc5 apps.internal_ops.tests apps.internal_ops.test_capabilities --settings=config.settings_test --noinput
```

## IW2.8 — integrated security acceptance gate
Owner reported IW2.7 **74/74 passed (113.666 seconds)**. All 14 implementation milestones have targeted owner-reported green results. Add two cross-module HTTP acceptance cases (request/review/execution/replay/notification/audit/export, and revocation of existing sessions) plus an explicit PostgreSQL concurrent credit execution gate. No production logic or schema change in this acceptance commit. Neither new tests nor consolidated regression have run yet. Use local config.settings_test only; do not run against remote data. The concurrency test must actually run on PostgreSQL; a skipped test is not evidence. Browser and worker gates are isolated existing HC6 checks. Run these commands separately to avoid TransactionTestCase flush interference with seeded fixtures and to identify failures.

```cmd
python manage.py test apps.internal_ops --settings=config.settings_test --noinput
python manage.py test apps.accounts apps.notifications apps.automation apps.core.tests_help_center apps.core.test_help_center_v2 apps.core.test_account_navigation apps.core.test_public_rendering_performance apps.core.test_internal_performance apps.core.test_ip1_targets apps.core.test_ip2_shared_performance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.security_concurrency_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.support_browser_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.support_worker_acceptance --settings=config.settings_test --noinput
python manage.py makemigrations --check --dry-run --settings=config.settings_test
```

Acceptance conditions: zero failures/errors; review skips (explicit PostgreSQL and Chromium gates must not skip); no migrations; verify no unauthorized mutation, duplicate credits, raw audit/notification exposure or regressions in shared authentication/email/Help Center. Do not infer production security from local green tests. Before release: review and replace old unredeemed employee setup links and legacy approved resources lacking review digest; inventory invalid employee assignments and admin/bootstrap writers; assess pending support email authorization at dispatch and historical logs; test concurrent setup redemption, hierarchy edits and role/department revocation races; test deployed B2 private attachment isolation and production-like Redis/Beat/email provider in staging; inspect branch protection and CI; agree audit retention/append-only requirements. Keep unresolved release checks documented for later IW16/IW17/IW18; no automatic merge, deployment, data migration or production changes. Owner approval required before IW3, and release remains blocked until outstanding checks are resolved or explicitly risk-accepted.

### IW2.8.1 — shared compatibility corrections
Owner acceptance results: gate 1 187/187 passed (253.290s), gate 2 301 tests with 3 failures and 1 error (207.807s), gate 3 1/1 passed (4.101s), gate 4 1/1 passed (27.609s), gate 5 1/1 passed (8.319s), gate 6 no changes detected. Focused shared navigation/Help Center run confirmed 9 tests, 2 failures and 1 error (2.755s). Correct obsolete category dropdown expectations to required RadioSelect with all 10 categories, provide eligible organizational assignment to navigation employee fixture, and retain bounded two-query identity/scoped-count contract plus zero-query reuse. Two additional regression tests verify explicit category selection and denied roleless internal access with ordinary customer notification retention. Test-only changes; no production authorization or form changes. The fourth original shared-gate failure remains unidentified. Focused suite expected 11 tests, full shared gate expected 303; neither has been rerun. IW2.8 remains open until the complete shared gate passes.

### IW2.8.2 — public avatar regression contract
Owner reported IW2.8.1 focused suite 11/11 passed (3.455s); complete shared gate 303 tests with one failure (208.385s). The remaining traceback identifies test_authenticated_public_navigation_defers_profile_photo_and_uses_subset: expected 32x32 but rendered 36x36. Verified both the pinned IW1 baseline template and current template use 36x36, with current account_navigation.css reserving the same size; the 32x32 test expectation already predates IW2. Update only the assertion to match the 36x36 dimensions on the deferred avatar itself. Preserve assertions that the actual profile photo is not eagerly loaded and that icon subset, notification drawer and account controls remain present. No production code or schema changes. Focused test and complete 303-test shared gate remain unexecuted after this correction. Other five acceptance gates previously passed. Keep IW2.8 open pending successful shared gate.

### IW2.8 final acceptance — validated
Owner reported final focused avatar test **1/1 passed (0.853s)** and complete shared gate **303/303 passed (219.210s)** after IW2.8.2. All six acceptance gates now passed based on owner-provided local results:

| Gate | Result | Duration |
|---|---|---:|
| Internal Workspace regression | 187/187 passed | 253.290s |
| Shared application compatibility | 303/303 passed | 219.210s |
| PostgreSQL concurrency | 1/1 passed | 4.101s |
| Browser acceptance | 1/1 passed | 27.609s |
| Background worker acceptance | 1/1 passed | 8.319s |
| Schema consistency | No changes detected | — |

493 tests across successful final acceptance suites, excluding repeated focused runs. IW2.8.1 and IW2.8.2 changed only tests and documentation after the other gates passed. IW2 implementation and local integrated acceptance are complete. No independent runtime execution by the assistant, no production readiness certification. Release conditions listed above remain open, including legacy remediation, queued support email eligibility, other concurrency races, historical diagnostic handling, staging storage/broker/provider isolation, branch protection/CI and audit retention requirements. Keep PR #1187 draft and the feature branch unmerged. Await explicit owner approval to start IW3. Carry forward IW1 performance baseline and targets, measure current post-IW2 behavior before optimization, and preserve the security regression contracts. This closeout changes documentation only.

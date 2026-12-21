# IW17 Batch A — Independent enterprise security and authorization validation

2026-12-18. Owner approved IW17.1 discovery and the seven-batch plan, followed
by consolidated A.1–A.10 on `feature/iw17-enterprise-security-performance-validation`.
Verified dev base `597c5a004863c7c5b145f2a07c244c3d92b4cec7`; IW16 PR #1202 merged
at that SHA (accepted head `db8d855312033cbf90a4e4838e4986d4ed003e31`).
[Final Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50415995187)
and [required CI contract](https://github.com/csbrotherslabs/lumispixel/actions/runs/50415995087)
passed. Seven workflows/ten jobs succeeded, the branch-specific PR1175 rehearsal
was skipped; IW12 base/candidate comparison was skipped in the PostgreSQL job
(trigger applicability requires reconciliation). Historical CI is not a new IW17
execution or an independent external penetration test.

## Scope and constraints

Discovery approved A (security), B (performance), C (capacity), D (reliability),
E (observability), F (remediation), G (acceptance and IW18 handoff). Reuse existing
domain contracts. IW17 validates an isolated exact candidate; IW18 owns authorized
production configuration, real-backup verification, rollout and activation.
No live environment, secrets, customer data, external service calls, CI dispatch,
PR, merge or deployment. No migrations, new grants, UX changes or test relaxation.
The repository's older IW16 status was reconciled from exact-head GitHub evidence.

## A.1–A.10 validation ledger

| Subtask | Source/contract review and protection | Evidence still required |
| --- | --- | --- |
| A.1 Surface/threat inventory | Independently enumerate all names/converters in internal_ops/urls.py (91 at baseline); both GET and POST, no hidden navigation assumption. Report download retains concealed GET/405 POST. | Execute HTTP route matrix and inspect denied responses and side effects. |
| A.2 Authentication/session | User.can_login, session generation, Django auth middleware, password recovery, decorators, fresh identity. Correct inconsistent non-login privileged account state below. | Existing session revocation tests, real HTTP early denial; no production session inspection. |
| A.3 Employee lifecycle | EmployeeProfile.can_access_internal, role/department active and consistent assignment, employee lifecycle views, fresh_capability_actor. | Legacy setup-link and employee inventory with sanctioned data; role, department, reset and invitation concurrency tests. |
| A.4 RBAC | Literal grant matrix spanning all 55 known capabilities, eight departments and executive-role overlay, superuser/outsider/unknown. | Execute both database backends; ensure no new grants without explicit matrix update. |
| A.5 Record/field scope | Approval and audit source scope, existing record and projection suites, customer privacy/read authorization, report ownership/revalidation. | Execute denied and allowed controls with populated fixtures (including hidden-field search and no audit on denial). |
| A.6 Tenant isolation/escalation | StudioLegacyMiddleware, existing gallery golden-path and IW13 MediaBoundaryTests; existing policy rejects mismatched actors; report and case scopes remain independent. | Run private media and multi-studio browser suites, isolated B2 sandbox signed URL expiry/revocation and attachment scope. |
| A.7 Financial/governance | Existing resource capability gates and independent approval/detail execution; new real-CSRF denial/method controls. | Run IW2 approval/concurrency, IW9 ledger and IW10 credit/quota tests; test no duplicate or unauthorized business effect. |
| A.8 API/input/media | HTTP route matrix; CSRF-enforced client, GET-only/mutation boundaries, escaped stored title and parameterized approval search. Existing scoped media/expiry/revocation coverage reused. | Execute synthetic tests and representative signed media staging journeys; no claim of exhaustive injection/XSS coverage. |
| A.9 Audit/dependency/configuration | Existing audit projection/export/no-store, test-only transport, provider credential isolation, reviewed requirements.txt and security settings. Requirements contain unlocked constraints; installed versions/advisories unknown. | Actual dependency advisory scan and installed version evidence, production security header/TLS/cookie verification, signed URL secret rotation policy, audit retention, branch protection/rulesets. |
| A.10 Consolidated acceptance | New discoverable test module plus existing domain suites; no CI definitions changed; final required CI deferred. | Execute focused PostgreSQL/SQLite tests, browser, concurrency and applicable media/worker/security gates; review all unexplained skips. |

## Confirmed correction — legacy privileged account status divergence

The ordinary EmployeeProfile.can_access_internal property already requires
User.can_login; can_enter_internal and has_capability checked only is_active before
their profile-free superuser shortcut. An authenticated superuser whose stored
account_status was suspended, deactivated or scheduled_for_deletion but whose
is_active flag remained true could pass that shortcut. fresh_capability_actor
reloaded the account, but called the same permissive helper. Governance routes
using the generic entry decorator inherited that gap. This is a source-confirmed
policy inconsistency, not evidence of actual exploitation or an affected live
account. Governed lifecycle transitions normally synchronize these fields and
invalidate sessions; legacy/import/direct ORM writers must not be trusted to do so.

Use the canonical User.can_login predicate before the superuser shortcut in both
entry and capability helpers, and in the decorator's early account rejection.
Preserve known-capability-only grants, ordinary role/record scope, active
profile-free superuser path and the existing restricted/pending account
can_login semantics (domain-specific active/verified/reset rules remain stricter).
Do not change account statuses, session generation, database schema, role grants,
permission concealment for eligible staff, views, templates or workflow flags.
No claim that this removes all transaction-level revocation races.

New `apps.internal_ops.test_iw17_security.EnterpriseAuthorizationTests` provides
nine test methods: exact grant vocabulary/department matrix; executive overlay;
fresh role revocation and mismatched actor; non-login statuses and preserved
restricted semantics; anonymous/customer denial across registered routes;
existing-session superuser denial; real CSRF and method guard; scoped literal
search; stored-input escaping. The three entry sweeps are intended to cover
91 routes x two methods x three actor contexts = 546 HTTP checks at baseline.
A real private approval and negative audit/approval-state assertions prevent
relying only on missing identifiers. The artifact download sweep uses an unknown
UUID; existing IW15 execution tests must exercise real artifacts and owner scope.
A route test is not an exhaustive endpoint-by-actor-by-record authorization
proof: use existing domain-specific tests for permitted operations, record and
field constraints, and execution semantics.

## Actual evidence

- Exact dev baseline and approved dedicated branch verified/created via GitHub.
- Targeted source inspection of access, decorators, account model/manager,
  internal routes and relevant view decorators, governance/approval, reporting
  download, studio middleware, settings and existing domain regression tests.
- Python compilation of the two changed runtime files and new test module passed.
- Actual revised access.py executed with isolated stub actors, organization and
  Django exception; independent literal matrix constants extracted from the
  new module. 1,000 comparisons passed, including capability vocabulary,
  department and executive-overlay grants, unknown capabilities and non-login
  admin denial. This is not Django, ORM, database or HTTP execution.
- Full checkout unavailable; direct Git transport failed TLS verification and
  Django is not installed in scratch. No TLS bypass attempted. No Django suite,
  dependency advisory scan, browser or real provider validation executed here.
  No synthetic scan output or claim of zero vulnerabilities.

## Local acceptance (isolated checkout only)

Pull the candidate and record git SHA, Python/Django versions, database backend
and complete pass/fail/skip evidence. Use settings_test with local/loopback
database; never inherit production credentials or run against production.

```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw17_security apps.internal_ops.test_capabilities apps.internal_ops.test_module_access apps.internal_ops.test_approval_scope apps.internal_ops.test_audit_security apps.internal_ops.test_record_scope apps.internal_ops.test_data_projection --settings=config.settings_test --noinput
python manage.py test apps.accounts.test_password_recovery apps.internal_ops.tests_support_hc5 apps.internal_ops.test_iw13_foundation apps.internal_ops.test_iw13_security_operations apps.internal_ops.test_iw15_execution apps.galleries.test_critical_workflows --settings=config.settings_test --noinput
```

Run focused suites on SQLite (LUMISPIXEL_TEST_SQLITE=true) and PostgreSQL
(LUMISPIXEL_TEST_SQLITE=0). Existing explicit PostgreSQL concurrency and browser
acceptance remain mandatory at G; run targeted PostgreSQL security concurrency
if new execution/race behavior is found. New tests are discovered by full
Django CI; preserve all established CI gates and no-skip policies. No workflow
changes or PR before separately authorized final CI.

## Dependencies, configuration, and production-like security

In an isolated environment install the repository's actual declared runtime
requirements; record resolved package names/versions (no secret URLs). Run
`python -m pip check` and an independently installed trusted pip-audit tool against
that environment (e.g. `pip-audit --strict --format json` from an audit-only
environment with target environment package path or sanitized resolved input).
Record scanner/version/date/advisory IDs/affected versions; do not claim clean
if unavailable or dependency resolution/audit fails, and do not auto-upgrade
runtime dependencies without regression evidence. requirements.txt is not a
lockfile; package resolution must match the candidate environment. CI success
alone is not an advisory scan. Review actual provider/client/browser dependencies
and deployment OS separately before release; no external scan of production.

On staging verify app/edge HTTPS, trusted proxy header handling, secure/session
cookie flags, private/no-store, signed URL isolation and expiry/revocation,
all prohibited operations and no observable business-side effects. Actual
provider and production credential/configuration review requires separate
authorization. Review historical branch protection/ruleset finding with owner;
no repository policy change. For actual legacy employee and unredeemed setup
links, audit only authorized sanitized records; no automatic promotion, repair,
cleanup or notification. Retention and tamper-evidence review remains open;
existing audit records are not asserted database-level immutable.

## Risk disposition and next step

| Finding | Severity / status |
| --- | --- |
| Inconsistent non-login privileged account authorization | High; corrected in source, pending runtime regression, no known live exploit |
| Unverified active session, domain revocation, financial and media isolation regression | High; pending scoped runtime exercises |
| Unresolved package advisory/configuration and branch protection review | High-priority validation pending; no specific vulnerability alleged |
| Legacy identity/approval evidence, audit retention and backup-copy governance | High; pending authorized inventory and owner disposition |
| Staging private media/provider integration | High; pending isolated staging |
| Remaining capacity, real backup, monitoring, rollback and production verification | IW17 B–G / IW18 prerequisites, unchanged |

A is implementation candidate only, not security-certified. Proceed to B only
after owner acceptance and review of targeted runtime findings or explicitly
agreed continuation with validation open. Do not merge, start discretionary CI,
or activate production.


## Owner-reported local acceptance and Batch B authorization (2026-12-18)

Owner reported the two requested consolidated local suites passing: 46/46 in
52.209s and 69/69 in 59.950s, plus migration drift check "No changes detected",
and explicitly requested Batch B. 115 successful test executions, not necessarily
115 unique tests. Verified branch parent at 1063ce2f66ab7278938150087a827e11852a8f38;
local SHA, backend/version and individual test logs not supplied. This is
owner-reported runtime evidence, not independently executed or exact-head CI.
Record remaining dependency advisory, legacy/branch policy, provider/staging,
backup and phishing/security operations verification as open. No merge or
production activity. See [Batch B](iw17-batch-b.md).

# IW6.4 — Authorization and privacy foundation
Implemented .1–.8; local validation pending. Existing IW5/legacy customer population unchanged. No new HTTP customer routes, note persistence, verification bypass or account mutation. Capability grant policy: Support gets photographer, segments, notes read/write and lifecycle request; Executive department/role gets those plus security read; verification assist and lifecycle execute reserved to superuser through existing known-capability rule. These last action capabilities authorize future preflight only, never execution. Finance/engineering/AI/HR/marketing retain existing specialist boundaries; inactive or inconsistent employee denies access. Existing superuser entry semantics preserved. New reads reload current account/assignment, do not accept caller profile. No expansion of legacy customer routes except targeted audit retrieval; existing customer resource summaries retained until replacement, new owner-attributed projections require both customer and domain caps.
## Record and field policy
Global customer-read population (not tenant content) per existing Support/Executive contract. Exact UUID target, noncustomer or absent returns None, unauthorized actor denied before target lookup. Allowlisted contact/basic classification for customer read, marketing/last workspace only private, verification/reset/last login only security; absent marketing value None distinct from false. No credential, token, notes, biometrics, payment or raw ORM/JSON returned. Customer-linked workspace requires owner or qualifying membership; resource workspace requires owner plus domain capability, never preferred studio, member or guessed workspace ID. Support counts and recent IDs use existing visible_tickets. No cross-tenant content reader introduced.
## Audit
Exact customer/view/accounts.User/UUID scope makes unrelated employee/system predicates redundant. Preserve existing approval-linked restriction using metadata approval_reference + visible_approvals, including malformed/unmatched references. Existing general audit policy unchanged. Legacy customer view uses targeted query and deferred non-display fields, same actor labels and audit write. New history projects fixed summary, event ID/actor ID/time only; max 100. New partial index (target_id,-created_at,-id) on exact tuple, migration 0013. Standard transactional AddIndex; production rollout must assess lock/build impact (do not deploy here). Benchmark actual PostgreSQL plan; no guarantee of index selection.
## Action foundation
Lifecycle preflight accepts explicit expected status and is_active, enumerated active/restricted/suspended transitions, bounded reason, qualifying customer; reject self, staff/superusers and any employee-linked account. Review routes active Executive high/critical; require approved persisted typed payload version, exact UUID, separate requester/reviewer/executor (stricter proposed policy), fresh current grants, digest-bound review evidence, current expected state. No request persistence/executor implemented; generic restriction approval remains review-only. IW6.10 must implement locking/atomicity, audit, idempotency, session/API/link/background enforcement and explicit transition semantics. No permission from a preflight return value. Notes and verification grants reserved; no action endpoints.
## Acceptance
Run functional security tests, IW6.3 identity regression, existing capability/module/record/audit/approval tests, migration checks and local scoped enterprise benchmark. Compare targeted audit query results against existing scope and capture plans. No production scheduling or merge. Final route/HTTP, concurrency, scale, browser and CI acceptance remain outstanding.

## Local validation commands (Windows CMD)
```cmd
python -m compileall -q apps/internal_ops
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw64_customer_privacy apps.internal_ops.test_iw6_identity_contracts apps.internal_ops.test_iw6_customer_identity --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.tests_customer_operations apps.internal_ops.test_capabilities apps.internal_ops.test_module_access apps.internal_ops.test_record_scope apps.internal_ops.test_data_projection apps.internal_ops.test_iw3_performance apps.internal_ops.test_audit_security apps.internal_ops.test_approval_scope apps.internal_ops.test_approval_validation --settings=config.settings_test --noinput > iw64-regression.log 2>&1
set IW6_SCALE=moderate
set IW64_SAMPLES=30
set IW64_EXPLAIN=1
set IW64_STRICT_LATENCY=1
python manage.py test apps.internal_ops.iw64_audit_scale_acceptance --settings=config.settings_test --noinput > iw64-audit-moderate.log 2>&1
set IW6_SCALE=enterprise
python manage.py test apps.internal_ops.iw64_audit_scale_acceptance --settings=config.settings_test --noinput > iw64-audit-enterprise.log 2>&1
set IW6_SCOPED_SAMPLES=10
python manage.py test apps.internal_ops.iw6_concurrency_acceptance.ScopedEmployeeAcceptance --settings=config.settings_test --noinput > iw64-scoped-enterprise.log 2>&1
set IW6_SCALE=
set IW64_SAMPLES=
set IW64_EXPLAIN=
set IW64_STRICT_LATENCY=
set IW6_SCOPED_SAMPLES=
```
Audit harness uses prior local-only fixture, 100k/1M global audits plus 5k target audits and one approval-linked event. It compares exact IDs with legacy visibility for three actor types, measures 30 calls each, enforces <=3 SQL statements and optional strict latency, emits sanitized execution plans, and verifies read-only history. Scoped HTTP benchmark retains baseline observational latency flags (directory search/filter still belong to IW6.6). Test DB applies 0013 automatically. Do not run production migrate. No claims of execution until logs supplied.

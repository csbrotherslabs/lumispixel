# IW17 Batch D — Enterprise reliability, failure recovery and disaster recovery validation

2026-12-18. Owner approved C and authorized D on the existing branch
`feature/iw17-enterprise-security-performance-validation`. Verified feature
parent `55dd34986b094a583b535b6dced7bccb2bfbc2b0`, dev
`597c5a004863c7c5b145f2a07c244c3d92b4cec7`, no open IW17 PR.
Preserve all existing access, financial, data, provider and execution
contracts. C bounded operating point passed; retain 12-user latency
findings for F/staging. No deployment, production traffic, real provider
operations, scheduling, data mutation, schema or runtime configuration
changes, PR or discretionary CI.

Use the canonical [deployment rollback/incident recovery](deployment-rollback-incident-recovery.md),
[backup/recovery](backup-restore-recovery.md), [database restore](../database-backup-restore.md),
[Redis/Celery](redis-cloud-celery.md), [reliability gate](../reliability-ci-gate.md)
and [IW16 continuity](iw16-batch-d.md) contracts. This is a validation overlay,
not a duplicate runtime recovery engine or permission to test production.

## D.1–D.10 implementation/evidence map

| Subtask | Implemented or reused | Local/release evidence |
| --- | --- | --- |
| D.1 Database failure and recovery | Actual PostgreSQL divide-by-zero inside transactional handler, verify effect rollback and retry history; close/reconnect DB session on second committed claim, recover stale attempt; verify current connection/state and single committed replay. Both platform and workflow engines. | Explicit PostgreSQL test; real provider failover, WAL/PITR and connection-loss-during-commit remain staging obligations. |
| D.2 Redis/broker failure | Isolated readiness checks: DB fault stops broker probe; actual local DB check + simulated Redis connection exception and successful recovery, two-second connect/read budget, client close, generic 503/no-store and liveness independent. Reuse existing persistent work/broker outage and Celery contracts. | No real Redis/worker restart or TLS/provider probe; stage with dedicated broker/worker after approval. |
| D.3 Worker loss and recovery | Real committed claim, close/reconnect application DB session, age claim synthetically, scan, preserve interrupted attempt, reclaim and succeed. | Actual test DB transitions; not OS SIGKILL or broker redelivery. |
| D.4 Idempotent replay/quarantine | Both engines reject old and duplicate attempts; one synthetic committed audit effect, three preserved attempts retry/interrupted/succeeded. IW16 concurrency races retained, including damaged claims and bounded scanner. | Local PostgreSQL races and recovery gate; real worker redelivery requires isolated worker process and broker. |
| D.5 Storage and edge degradation | Existing storage deletion retry/quarantine, multipart outage and idempotency tests. New temporary local gallery byte copy/loss/restore test verifies expected digest/size and rejects mismatched tenant owner; readiness neither probes storage nor claims media healthy. | Local bytes only; actual B2 archived version, Cloudflare safe delivery and recovery retrieval separately verified at release/IW18. |
| D.6 Business reconciliation | Reuse IW12 email ambiguous outcome/outbox, IW15 report retry/artifact, IW9 currency and ledger parity, IW11 incident governance, support transaction boundaries. Restore projections include invoice/payment, durable claim and attempt, uncertain email/attempt, approval, actual rendered report artifact and run. | Execute exact focused domain modules; no external resend, report delivery or provider settlement. |
| D.7 Backup/restore drill | Explicit actual pg_dump custom archive from migrated synthetic test database; create unique new test database; pg_restore atomic/no owners/no ACLs, no overwrite, real canonical verify_database_restore and Django check in isolated child, compare 15 representative projections. Source pre/post backup audit markers demonstrate snapshot boundary. | Local PostgreSQL and compatible command-line tools required. Real provider backup/versioned media restore remains separate mandatory control. |
| D.8 Restored data integrity and recovery measurement | Compare selected records/bytes, current migrations and release schema via canonical verifier, inject valid-FK tenant mismatch only in disposable copy, demand verifier rejects; verify source intact, destroy target/archive. Dump/restore/verification elapsed seconds. | Local observed timing only; cannot compute provider RPO/RTO or promote destructive drill. |
| D.9 Rollback and incident readiness | Reuse established incident two fresh recovery observations, independent governance, safe dependency-scoped degradation and rollback contracts. Operator staging exercise/checklist below. | Isolated rollback rehearsal from a real release artifact and migration plan plus measured provider/worker recovery not performed here. |
| D.10 Consolidated reliability gate and evidence | Seven discoverable focused tests (four isolated Django checks and three pure tooling safeguards) included in existing reliability test aggregator; two explicit PostgreSQL tests. Link evidence and outstanding release gates. | Owner local outputs, exact SHA, final required CI and applicable staging/provider evidence. No automatic activation. |

## Test implementation and safeguards

- `test_iw17_reliability.py`: real health view responses with dependency
  faults injected at the check boundary, actual isolated DB readiness on
  recovery, fake Redis client (no network); no provider credentials.
  Local media test uses temporary source and archive FileSystemStorage,
  synthetic bytes, valid database owner and file key, no writes to the
  configured live media root. It is a local copy-integrity exercise, not
  cloud archive version verification.
- `iw17_recovery_acceptance.py`: explicit PostgreSQL transactional test.
  Both engines perform an actual failed SQL statement after a synthetic
  transactional effect, prove rollback and retry, persist and close the DB
  session after attempt two, reopen, age the committed claim (test-only),
  recover and replay attempt three. Old claim and duplicate delivery must
  not execute a handler. No real kill, outage, scheduler or broker.
- `iw17_restore_tools.py` and pure tests: loopback numeric address sourced
  from the actual test DB session; test_ source name, strictly generated
  target `test_iw17_restore_<32hex>`, no arbitrary DSN, shell, clean/create
  flags on restore, explicit user/port/host/no-password flags, bounded
  subprocess execution, no database password in arguments. Child env
  allowlists OS execution variables and pins only explicit local test
  credentials; no inherited libpq service/host/options or provider
  credentials. Verifier child disables dotenv loading and verifies actual
  target name/host/port before running the unchanged command.
- `iw17_restore_acceptance.py`: source is Django's disposable migrated
  PostgreSQL test database under config.settings_test, no production
  seed or backup access. Requires actual matching tools on PATH and
  a local test role allowed to create its own temporary database. A
  uniquely named target is created with template0 (no reuse). Archive
  inside TemporaryDirectory, no dump/log artifact retention. Copy is
  verified before deliberate negative-control corruption. Query results
  never printed. Delete only the target created successfully in this test,
  after verifying source test guard again; if process is externally killed
  inspect any uniquely named leftover on the isolated test cluster and
  remove only after confirming ownership; never drop arbitrary databases.
  Child processes cap at 600 seconds each. Fail on missing tools, version
  incompatibility, restore failure, missing verification, projection mismatch
  or corruption accepted; no skip or fallback to mocks. Do not run against
  a shared or production cluster. Native media retrieval is not included in
  the PostgreSQL archive; tested separately with local bytes.

The drill deliberately permits only logical backup of a **synthetic source**.
Existing canonical verifier remains unchanged. The emitted IW17_RESTORE
contains aggregate timing, 15 projection checks, snapshot boundary,
verifier success, negative control and disposable target removal, no
credential, database name, ID, token, bytes or raw SQL. The before and after
marker confirms a logical restore point (not PITR). Times measure local
dump, restore including temporary database creation, canonical verifier plus
system checks, not total production disaster recovery, failover or RTO.
Provider-backed RPO unknown. No new runtime dependencies or migrations.

## Local acceptance commands (Windows CMD)

Use exact feature checkout and dedicated disposable PostgreSQL with the
existing config.settings_test credentials. Do not use production settings.
The new discoverable tests run with the existing reliability gate; the
explicit PostgreSQL tests are intentionally dotted labels, not test_ modules.

```
git rev-parse HEAD
python manage.py test config.test_reliability_gate apps.core.test_database_restore_verification --settings=config.settings_test --noinput
python manage.py test apps.automation.test_iw12_execution apps.automation.test_iw12_obligations apps.internal_ops.test_iw12_workspace apps.internal_ops.test_iw15_execution apps.internal_ops.test_iw9_reconciliation_optimization apps.internal_ops.test_iw11_incidents --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw17_recovery_acceptance apps.internal_ops.iw16_concurrency_acceptance --settings=config.settings_test --noinput
```

For actual dump/restore, first check the PostgreSQL command-line tools:

```
pg_dump --version
pg_restore --version
python manage.py test apps.internal_ops.iw17_restore_acceptance --settings=config.settings_test --noinput > iw17-restore.log 2>&1
```

Use server-compatible PostgreSQL utilities (prefer matching major version)
and the existing local test role with CREATEDB. If utilities are not on PATH
or the local role lacks this privilege, report blocker; do not use privileged
production credentials or bypass guards. Actual restore exercise may require
more than the regular suite; do not repeat unrelated B/C tests during D.
Send test summaries, exact SHA, tools versions and sanitized IW17_RESTORE
evidence. Do not supply dump files, database connection strings or raw
provider credentials. At G execute explicit D gates and mandatory existing
CI/reliability/DB/concurrency/security gates exact candidate; no unexplained
skips. CI workflows unchanged.

## Independent staging/release readiness checklist (not executed here)

Operations/database owner to confirm separately authorized, isolated
release-like staging environment, no production writes/provider sends,
dedicated test substitutes, exact code/image and migration compatibility.
Record operator, environment, backup/recovery point, fault start, detection,
containment, recovery, validation, reconciliation, signoff and measured
elapsed intervals in sanitized evidence. Use existing canonical runbooks.

1. Verify recent provider backup and restore a representative recovery point
   into separate isolation; verify migrations/relations, tenant safety,
   business ledger and pending/uncertain work. Compare to source manifest.
   Rehearse PITR and use measured last recoverable committed transaction for
   RPO; use measured detection-through-reopening for RTO. Existing targets:
   24h maximum RPO pending PITR, 1h or better with PITR; 4h RTO full recovery
   drill. Targets are not provider guarantees or certified results.
2. Verify media recovery separately from database restore: retrieve actual
   representative immutable archived object/version in isolation, compare
   nonempty bytes/digest and scoped reference, never overwrite live objects.
3. Simulate DB unavailability, Redis transport failure and worker stop in
   staging only. Keep unsafe operations disabled; do not purge queues or
   reset ambiguous attempts. Restore dependency, observe queue age/backlog
   drain, replay only authorized idempotent effects, verify uncertain
   outcomes via authoritative provider/business evidence before retry.
4. Rehearse application rollback using two exact release artifacts and
   migration plan: stop rollout on readiness/representative workflow
   failure; only redeploy known-good schema-compatible version, otherwise
   enter safe maintenance and restore/reconcile per runbook. Never fake
   migrations, blindly reverse destructive migrations or reset business
   status. Recheck liveness/readiness, auth, galleries, CRM and workers.
5. Confirm incident monitoring has fresh recovery observations and audit
   evidence; demonstrate financial per-currency reconciliation, email
   ambiguity, storage deletion quarantine and report artifact authorization;
   explicitly review discrepancies. Restore safe automation last.
6. Capture actual achieved RPO/RTO and data/media integrity, retain adverse
   findings and remediation owners; do not claim recovery-ready until
   genuine backup restore plus verification passes. Provider failover,
   alerting, worker kill/redelivery and rollback timings remain open for
   E/F/G/IW18 according to owner-authorized scope. No production activation
   until separate explicit authorization.

## Actual implementation checks

Targeted source review of canonical health, storage, execution, tenant
integrity, restore verifier and runbooks. Python compilation passed for all
five new modules; three pure restore-tool tests passed (0.000s). No Django,
PostgreSQL server or local pg_dump/pg_restore in scratch, so no claim of
actual HTTP, ORM, connection recovery, local media or dump/restore
execution yet. Existing domain gates preserved; no runtime change.
Owner local acceptance and review pending. No merge into dev or production
activation.


## Owner local reliability acceptance (2026-12-18)

Owner reported the three previously requested local test groups all OK:

| Test group | Passed | Runtime |
| --- | ---: | ---: |
| Reliability gate and restore verifier regressions | 29/29 | 4.975s |
| IW12/IW15/IW9/IW11 business recovery and reconciliation | 79/79 | 65.249s |
| Explicit IW17 PostgreSQL recovery and IW16 concurrency acceptance | 3/3 | 13.987s |

111 passing test executions; owner-reported summaries, not independently
executed, and counts are not asserted to be unique across suites. Exact local
checkout SHA, PostgreSQL version and raw test logs unprovided; feature HEAD
verified as `58b55ff734fe240b791792afcb0aee42920ef856` at review.
All reported groups passed without reported errors. This covers the new
dependency readiness/media and guarded restore tool tests plus existing
reconciliation, recovery and explicit connection-loss/replay/race checks.
Actual synthetic PostgreSQL dump/restore exercise still pending: obtain
pg_dump and pg_restore versions and IW17_RESTORE sanitized log with final
test summary. No need to repeat these three groups during this batch absent
a code change. Do not infer backup/restore or provider DR success from mocked
verifier tests. No Batch D acceptance until the explicit drill is reviewed
or owner separately resolves a documented blocker. No CI, merge or production
activation.


## Owner synthetic logical restore acceptance (2026-12-18)

Owner established the Windows PostgreSQL 19 binary directory on the current
CMD PATH and reported `pg_dump (PostgreSQL) 19.0` and
`pg_restore (PostgreSQL) 19.0`. Independently reviewed submitted
`iw17-restore.log`: explicit PostgreSQL test **1/1 passed (15.001s)**, Django
system check no issues, successful disposable test DB teardown.
Exact local SHA not supplied; feature HEAD verified as
`b8730c4967053374fc561c579f87641bfac31146` during review. Reported utilities
and log are owner-provided evidence, not independent execution.

| Evidence | Result |
| --- | --- |
| Synthetic source population | 2 workspaces |
| pg_dump duration | 0.679377s |
| pg_restore including disposable target creation | 5.411715s |
| Canonical verifier plus system check | 2.016593s |
| Sum of measured phase durations | 8.107684s |
| Entire explicit test | 15.001s |
| Representative projections | 15 matched |
| Logical snapshot boundary | Verified |
| Canonical restore verifier | Passed |
| Tenant corruption negative control | Rejected |
| Disposable restore target | Removed |

The actual logical database archive and restore succeeded, with expected
source snapshot boundaries and canonical verification. The negative control
established that a valid-FK tenant ownership violation is rejected; source
integrity and cleanup assertions passed. Media bytes were not restored by
the DB archive (explicit false in evidence); synthetic local byte copy/
restore is covered separately in the owner-reported reliability suite.
No actual production/provider backup, WAL/PITR, media archive retrieval,
Redis failover, OS worker termination or release rollback exercised. The
8.108s phase sum and 15.001s test duration do not establish provider RPO or
production RTO. Existing release objectives and gates unchanged.

Combined owner test summaries: 29/29 reliability and verifier, 79/79
reconciliation, 3/3 recovery and concurrency, 1/1 actual local synthetic
restore = 112 passing test executions (not unique test count; no independent
execution claim). Local Batch D acceptance evidence complete within
approved scope. Recommend owner approval and progression to Batch E,
independent observability/operational monitoring validation. Real provider
DR and release-like evidence remain open for authorized staging/IW18 and
final exact-candidate CI. No repeat local D test needed absent relevant code
change. No CI dispatch, merge, or production activation.

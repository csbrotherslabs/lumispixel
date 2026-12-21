# IW16 Batch D — Business Continuity & Operational Readiness
2026-12-18. Owner reported Batch C 35/35 local tests in 29.779s and authorized
Batch D. Verified feature parent `aa4a10af8dbc7e839d485a85a81cf3087a06910f`,
unchanged dev `2e8c14dd9b8757fa2ed4da36346d4a94a691b847`, no open feature PR.
Continue the same branch; no CI dispatch, production probes, live scheduling,
provider calls, deployment or merge.

## Concrete recovery gap and correction
IW12 platform stale recovery called the terminal attempt update without first
establishing the current committed claim. Missing active attempt evidence raised
inside a transaction covering the entire scan, rolling back recovery of other
jobs. Workflow recovery already quarantined missing history but did not check
the attempt outcome or missing claim timestamp. Direct matching-number
execution also lacked a pre-handler evidence guard.

- Reuse the existing persisted `LegacyExecutionOutcomeUnknown` code and
  execution_uncertain finding, now consistently recognized for platform and
  workflow sources. An active attempt requires a positive attempt number,
  matching unfinished running history and a present claim timestamp.
- Under the existing parent row lock, directly executing or scanning a
  recoverable stale row with absent/contradictory evidence quarantines it
  as failed/outcome unknown without running its handler. RUNNING rows with
  missing claim timestamps are eligible for conservative quarantine. The
  scanner continues to other records; no invented attempt, no inferred
  completion or rollback, no attempt counters/budgets reset. Existing evidence
  is retained, even if inconsistent. Healthy stale claims still record an
  interrupted attempt with existing backoff/attempt budgets; late workers
  remain fenced. Valid fresh running claims are not reclaimed.
- Existing platform and workflow recovery services reject the unknown code.
  The platform jobs register displays Outcome unknown and removes the retry
  action for that state; the existing findings reconciliation classifies it
  as execution_uncertain, not execution_failed. No new queue, alert type,
  task engine or audit mutation service. Existing aggregate platform failed
  stock still counts terminal failed rows (including unknown outcomes); no
  new stock metric or fabricated attempt-flow result.
- No change to explicit manual recovery policy for other historical failed
  records, email ambiguity, provider reconciliation, approval, tenant scope,
  registry, schedule, attempt budget, broker, or reporting activation guards.
  Existing transaction/row locks and skip_locked remain; extra indexed
  active-attempt existence query per claimed/stale row. No schema change.
  Measure worker/scanner query cost and mixed concurrency in F.

## Continuity control and evidence map
This is a routing/checklist overlay, not a second runbook or certification.
Use [Batch C](iw16-batch-c.md) for change approval/evidence and the existing
[rollback and incident recovery](deployment-rollback-incident-recovery.md),
[backup and restore](backup-restore-recovery.md), [database restore](../database-backup-restore.md)
and [Celery/Redis](redis-cloud-celery.md) runbooks.

| Area | Existing authority / safe next action | Evidence and limit |
| --- | --- | --- |
| Worker / workflow recovery | IW12 execution, scanners, attempt fences, governed retry and Findings; investigate unknown outcomes rather than reset/replay | New synthetic damaged-claim/broker failure tests; no worker restart or broker failover exercised here |
| Incident response | IW11 incident engine requires fresh recovery samples before resolve, rechecks on transition, uses existing assignment and notices | Existing incident gate; no actual outage or paging exercise |
| Database recovery | Existing PostgreSQL-only verify_database_restore checks current migration plan, core tables, critical gallery relationships, release schema and registered tenant integrity; use isolated restored DB | Existing command tests mock DB; not proof a real backup was restored. Actual restore and measured RPO/RTO required |
| Media and provider failure | Existing B2/Cloudflare runbook preserves object versions, immutable references and pending deletion; distinguish delivery from origin loss | No object retrieval, network probe, provider failover or deletion exercised |
| Email and ambiguous external effects | IW12 email_recovery locks uncertain delivery; verify provider acceptance prior to any resend, never automatically recreate secure links or retry unknown sends | Existing outbox and provider evidence tests; no actual send/lookup |
| Financial reconciliation | Existing IW9 currency-specific recorded invoice, payment, credit and refund ledger reconciliation; compare source evidence, not cross-currency sums or assumed settlement | Existing reference/optimized parity and integrity tests; no provider settlement or live data inspected |
| Reporting recovery | IW15 request/attempt publication fence, bounded scanner, approved owner retry, checksum/evidence revalidation and artifact/recipient scope | Added isolated broker failure regression; production admission/delivery still disabled. No live report or delivered message |
| Configuration and activation | Batch C allowlisted current-process settings, existing startup validation, exact release SHA, independent approval, rollback evidence | No deployment settings inspected; web process switches not proof of external readiness |

## Required production-like exercise sequence (not performed)
- Establish exact candidate and isolated environment; disable live sends,
  provider mutations and schedulers; approve scope and sanitized evidence.
- Follow canonical backup runbook, select recovery point, restore into a
  separate PostgreSQL database, use existing verifier and actual representative
  data/tenant integrity checks; verify media recovery separately. Record
  observed RPO/RTO vs existing targets (maximum 24h RPO pending PITR,
  target 1h or better with PITR; 4h RTO). Do not use live database as target.
- Simulate broker/worker failure, observe durable backlog, restore services,
  verify fenced processing and reconciliation; distinguish actual dispatch
  from candidate counts. Quarantined unknown outcomes require independent
  business-effect verification before a separate authorized operation.
- Exercise controlled reversible rollout failure, schema-compatible rollback,
  readiness/liveness, authenticated representative journeys and async recovery.
  No queue purge, forced status reset, reverse migration or external resend
  to make the exercise appear successful. Record actual timings and outcomes.
- Before production rollout independently verify provider/configuration,
  retention/holds, current backups, alert ownership, access and change review,
  rollback and reconciliation. Capture accountable owner, approval, candidate,
  environment, recovery point, duration, expected and observed results,
  discrepancies and signoff. Protect logs/evidence; no secrets or customer
  records in Git. Actual production activation remains separately authorized.

## Targeted acceptance
Six additional focused tests: damaged platform claim alongside good recovery
and repeat scan, late/direct inconsistent claim before handler, missing
timestamps, broker outage and subsequent durable platform/workflow scan,
admin presentation of uncertain platform jobs/no retry, and isolated report
dispatcher failure and subsequent single artifact. They do not simulate an
actual service restart, real broker, actual financial settlement or restore.
Static compilation passed for all nine changed Python files; template block
nesting passed for the existing Automation Center template. Isolated execution
of the actual quarantine/recovery/direct-fence functions for both engines
with stubbed ORM/history/transaction interfaces passed for missing evidence,
contradictory outcome, missing timestamp, healthy continuation and direct
rejection. These checks do not execute Django ORM, real transactions, tasks,
HTTP or provider interactions. Selected scratch environment has no repository
checkout or Django runtime. Local acceptance command (isolated settings):
```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.automation.test_iw12_execution apps.automation.test_iw12_obligations apps.internal_ops.test_iw12_workspace apps.internal_ops.test_iw15_execution apps.core.test_database_restore_verification apps.internal_ops.test_iw9_reconciliation_optimization apps.internal_ops.test_iw11_incidents --settings=config.settings_test --noinput
```
Full exact-candidate DB, security, concurrency, migration, responsive browser,
performance and required CI remain F/G gates. This batch is not production
readiness certification. Next: owner targeted acceptance and Batch E approval.

## Owner acceptance
Owner reported 83/83 targeted local tests passing in 72.789s and authorized
Batch E. Exact local SHA/backend not supplied. Production-like exercises and
full CI remain separate gates.

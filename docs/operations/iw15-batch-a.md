# IW15.2 — Batch A: Unified Reporting Architecture & Access Governance

Base: verified dev f7610027c83d65d122117fdb97f4808f7cba8574 (PR #1199).
Branch: feature/iw15-enterprise-reporting-center. No PR/CI/merge/deployment.

## Implemented foundation
- Code-owned 32-definition registry, 24 with canonical metric mappings and eight
  pending adapters (segmentation, plans, workers, five governance reports).
  Discovery/source authorization is all-or-nothing per fixed definition and
  dependencies. Batch B/D may add reviewed projections, not new grants.
- Fresh active verified employee/superuser checks, explicit positive read and
  generate department grants; no ordinary export/schedule/distribution/recovery
  grants. Existing domain capabilities, superuser-only boundaries, and IW14
  linked-family dependencies remain mandatory. Pending governance definitions
  are denied even for administrators pending scoped adapters.
- Closed UTC windows of at most 92 days, equal preceding window, bounded history
  read chunks <=91. Evidence adapter uses existing loader and cohort gate,
  separates historical daily versus exact-window observations; no summing
  stocks/distincts, no new summary calculations. Cohort family releases only
  gated whole-window observations without raw component rows, daily points,
  suppressed counts/coverage or run identifiers. Other observations carry
  canonical source/key/version/unit/grain, observation time and run ID.
  Full report summaries, comparisons, paired ratios, immutable versions and
  exact-window completeness checks beyond canonical evidence are later batches.
- Two additive records (0040): ReportRequest admission identity, format intent,
  period/currency, definition version, owner and cancellation state; ReportRun
  unique attempt and one running attempt, timestamp/status constraints.
  No claim/dispatch or actual execution function in A; run model is reserved.
  Owner-scoped idempotent admission, parameter collision rejection, cancellation,
  current source revalidation and atomic fixed-label audit. Admission/cancel only
  in isolated test settings; no route, schedule, worker, mail or provider access.
  Owner deletion nulls identity and prevents access; artifact retention and
  deletion policies need approval before E. Request format is intent only,
  not export authorization. Superuser cannot read another owner's requests.
- Audit allowlist includes two security actions; no ordinary broad audit grant
  added for these events. No raw values, recipient identities or payload copies.
  Sidebar remains disabled; no changes to existing UI, metrics or CI workflows.

## Verification and outstanding checks
Python syntax compiled for changed modules and migration. Dependency-light
contract harness used pinned actual Python registry, period and cohort policy
with framework/source doubles: 32 unique definitions, dependencies valid,
92-day split, 93-day/incomplete/future rejection, denied source cases, missing
values and linked suppression passed. This is not Django/DB execution.
No Django installed in execution shell; real database migration drift/system
checks, authorization, audit rollback, database constraints and PostgreSQL
concurrency remain to be validated. Run from candidate checkout, isolated DB:

    python manage.py check --settings=config.settings_test
    python manage.py makemigrations --check --dry-run --settings=config.settings_test
    python manage.py test apps.internal_ops.test_iw15_foundation apps.internal_ops.test_capabilities apps.internal_ops.test_audit_security apps.internal_ops.test_iw14_foundation --settings=config.settings_test --noinput

Use project SQLite test setting for quick feedback and PostgreSQL for constraint
and convergence verification. Later E adds actual concurrent execution/fencing
tests (no executor now). Do not reverse additive migration after real data exists
without approved retention/restore plan. No provider, storage or production
settings touched. Await owner local results and Batch B approval.

## Owner-reported acceptance — 2026-12-17

Owner reported 34 targeted tests passed in 14.864s (test database default),
then authorized Batch B. Candidate published as `d36713e7963827eb20d1d6a00b2eedd7a01010e7`.
Exact local checkout SHA, command output for system/migration-drift checks, and
database engine were not independently supplied. No remote CI or merge.

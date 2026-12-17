# IW14 Batch A — Business intelligence & product event foundation

Owner approved IW14 discovery and instructed all discretionary CI remain frozen until final acceptance. Verified parent `94a75d67ca2959b96397b6137f040c9c6fa027e5`; dedicated `feature/iw14-business-growth-intelligence`, dev base `cf1060bc7c92f55e4dd9e84992cddcb1edb5fde2`. No PR, deployment, merge or live analytics activation.

## Implemented
- Additive migration 0037: restricted ProductEvent (workspace identity, typed schema/policy version, digest, authoritative occurrence, receive and projection timestamps) and ProductWorkspaceDay projection (unique workspace/day/kind, positive event counts). No arbitrary payload, actor/customer profile fields, raw source id, IP, fingerprint, photos, search terms or biometric information. Workspace FK cascade covers workspace removal; digest is pseudonymous and not anonymous. Source event occurrence is historical and not a current-object count. No retention jobs or general deletion changes.
- Three deliberately limited creation adapters (gallery, lead, client) resolve exact source and workspace in a caller-controlled atomic transaction, canonical creation timestamp, bounded seven-day late window and deterministic unique source digest. Source authorization remains the domain caller's responsibility. Conflict fails closed; no generic ingestion endpoint, signal, live producer, backfill or user-provided timestamp/properties. Capture/processing switches are hard false in ordinary settings and require isolated-test marker even if overridden. Further rollout requires affirmative approval and validated deletion/consent, source eligibility and coverage.
- Durable event row serves as transactional outbox; bounded projection <=500 pending facts per call, reuse MetricAggregationLease, deterministic grouped increments, atomic acknowledgement, failure evidence, no monotonic ID watermark that could lose an out-of-order commit. New unscheduled argument-free Celery task invokes worker. No remote tasks or Beat changes. Updated observations mark overlapping prior metric snapshots stale. No irreversible automatic purge. No production capacity claim.
- IW5 registry extensions: additive observed event count and distinct workspace-day participation, plus governed unavailable placeholders for activation count/rate, 30-day active workspaces, paid conversion and activity retention. Reuse existing account and subscription/finance definitions without changing their versions. Capture via existing worker, no new request-time scan or snapshot registry. Actual event counts only where recent successful projection, no pending facts in window, and raw projected retained total reconciles to projection; absent source coverage means no zero or business-level completeness claims. Raw count reconciliation bounded to 90 closed UTC days; query cost pending PostgreSQL benchmark. Workspace-days are additive, not distinct period workspaces. No paid revenue, churn, CLV or acquisition inference. Other business definitions documented in approved discovery; later batches implement only when evidence supports them.
- Positive growth.read capability: executive department and superuser only, not executive role elsewhere by itself; fresh login-eligible verified active actor, no required reset, customer/photographer source capabilities required. No HTTP route, export, private drilldown or new grants to support, engineering, finance, or other roles. No change to existing financial/automation/IW13 authorization.
- Tests: synthetic disabled flags, tenant source scopes, idempotence, valid adapters, bounded projection, replay and atomic rollback, sanitized failure and recovery, missing/mismatched evidence, constraints, stale invalidation, registry and fresh authorization; separate PostgreSQL concurrent duplicate producers and projectors case.

## Validation (actual and pending)
All changed Python files parsed successfully with Python 3.12 AST in isolated scratch (static syntax only). Local full checkout not available; Django not installed in execution environment. The following isolated runtime commands were provided to the owner; reported results are recorded below.
```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw14_foundation apps.internal_ops.test_capabilities apps.internal_ops.test_iw13_foundation --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw14_concurrency_acceptance --settings=config.settings_test --noinput
```
Last command must use local PostgreSQL, not SQLite. Full exact-candidate CI and synthetic moderate/enterprise baseline versus candidate deferred to authorized final acceptance; no CI modifications. Check integration registry completeness, existing snapshot and permission regressions, concurrency across publication/late events, event/rollup reconciliation and query growth. Baseline and performance targets in discovery are proposed, not measured. Production activation remains blocked pending all source coverage, reconciliation, rights/deletion, retention and operational policies; no blanket compliance certification.

## Owner-reported local validation — 2026-12-17

GitHub feature HEAD verified at `af8668739df8d7eafabd385d6ac3495b41c58aa0` before documenting the results. Owner supplied passing terminal summaries in the sequence of the requested tests:

| Suite | Executions | Duration | Result |
| --- | ---: | ---: | --- |
| Consolidated functional/security suite (SQLite in-memory test database) | 27 | 7.586 s | OK, no skips reported |
| PostgreSQL concurrency acceptance (test_lumispixel_local) | 1 | 4.142 s | OK, no skips reported |
| Total | 28 | 11.730 s | OK |

These are owner-reported results, not independently executed by the assistant. Exact local checkout SHA, full command logs, Django system check and migration-drift output not included in the report; no claim of their verification. Performance and full regression/CI pending. No runtime change in this handover.

## Next
Await explicit owner approval of Batch A and authorization to begin Batch B. Batch B adds actual onboarding, gallery upload finalization, attribution and adoption producer contracts, without enabling live tracking; confirm source-specific permissions and exact success evidence first. Separate implementation for complete coverage, reconciled genuine zero, matured cohorts, nonadditive distinct-workspace aggregation and approved policy controls. No automatic outreach, experiment traffic, or production billing changes.

# IW5.11 comprehensive acceptance runbook

## Evidence and scope
IW5.10 owner results: 58 focused tests in 27.306s and one browser test in 26.243s, both OK. IW5.11 adds six integrated tests and one failed-slot recovery test. Expected focused total 65, browser separate. The assistant did not execute local tests. Production scheduling remains off. No migration added by IW5.11.

## Local Windows CMD execution
Use existing local PostgreSQL test settings. Never point test settings or fixtures at production. Run from repository root in the activated environment.

```cmd
git switch feat/iw5-executive-dashboard
git pull --ff-only origin feat/iw5-executive-dashboard
python -m compileall -q apps/internal_ops config
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw5_intelligence apps.internal_ops.test_iw5_operational apps.internal_ops.test_iw5_history apps.internal_ops.test_iw5_dashboard apps.internal_ops.test_iw5_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw5_scale_acceptance --settings=config.settings_test --noinput
```

Full opt-in scale, only after moderate gate:
```cmd
set IW5_SCALE_FULL=1
python manage.py test apps.internal_ops.iw5_scale_acceptance --settings=config.settings_test --noinput
set IW5_SCALE_FULL=
```

For strict local latency acceptance, set IW5_STRICT_LATENCY=1 before benchmark; clear afterward. Default benchmark records p95 without failing on timing variability. A result over 400 ms is an unmet target, not an accepted waiver.

## Benchmark method
Moderate fixture: 10k customer profiles/accounts including 1k photographer workspaces; 10k seeded audit events; 180 days synthetic historical snapshots. Full: 100k/10k/1M/400. Additional dashboard access audits are generated during measurement. Fixtures are isolated local test DB only. Small and large stages each measure 7/30/90 day requests, 30 samples after warm-up, nearest-rank p95, mean, median, response bytes, SQL query count; capture wall time and snapshot row count separately. No actual network, Redis, browser rendering or production concurrency included. Small vs large also changes historical coverage, so comparison is combined workload growth, not causal isolation of a single factor. Synthetic history is representative volume, not an audited reconstruction or complete reconciled history; live current source capture assertions check customer count and gallery bytes. SQL gate <=15 total and one snapshot query; local timing target <=400ms p95. For actual release benchmark, repeat on matched disposable PostgreSQL environment using same topology and connection settings, measure warm/cold, concurrency, request response and browser LCP, compare IW3 baseline. Record EXPLAIN (ANALYZE, BUFFERS) on synthetic/staging read queries with restricted output; inspect plans before adding indexes. No new index or pool changes.

## Accounting and security
Read-only superuser-only AI balance diagnostic checks reserve less settle/release, included consumption net reversals, purchased grants less settle plus reverse. Counts mismatches without exposing account identities. Unknown adjustments, unrecognized kinds, bad links, malformed grants and movement integrity fail diagnostic. Zero-opening/full-retained-history assumption is explicit; equations_match does not certify ledger completeness or grant provenance. No repair, no grant execution; event-volume contracts retain their existing scope and are not redefined as balances. Known grant writer resource_operations.execute_ai_credit_grant increments purchased balance and records purchase_grant. No exhaustive adjustment writer inventory established; do not infer adjustment sign. No production scan on GET.

Integrated tests exercise six staff departments, restricted financial/email/automation data, failed-run exclusion, rollback after snapshot publication, no capture/probes on dashboard, ledger equation match/drift. Scheduled recovery test retries same failed slot and checks durable error clearing. Dashboard SQL limits stock reads to current and comparison day and excludes overlapping non-daily rows.

## Release checklist (not automatically satisfied)
- [ ] Compile, system check, migration consistency, focused and full internal regressions, browser acceptance.
- [ ] Moderate scale and full opt-in scale evidence, query plan review, matched remote latency target.
- [ ] Manual desktop/mobile screenshot review, contrast, keyboard/screen reader verification with measured/zero/stale/unavailable/currency data.
- [ ] Staging actual Celery Beat and Redis TLS, worker termination during transaction, broker outage and redelivery, successful recovery with no duplicate publication; confirm no production credentials. Verify run status, lease slot, last successful observation, failure/stale state. Test interrupted publication and midnight rollover. Local direct task tests are not real broker crash tests.
- [ ] Confirm data retention approval, source provenance for unknown AI adjustments and legacy balances; no deletion enabled. Complete provider revenue, storage cost/quota, SLA and dependency health evidence in relevant later stories.
- [ ] Review inherited IW2/IW3/IW4 blockers, CI/branch protections, deploy/migration/rollback plan. No production activation or merge without explicit owner approval.

IW5.11 implementation is ready for local acceptance; no release certification until evidence is reviewed. IW5.12 records owner decisions, evidence and residual risks.

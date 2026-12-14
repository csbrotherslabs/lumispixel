# IW6.2B — Scoped and concurrent baseline
Run explicitly using local PostgreSQL config.settings_test. Moderate default; enterprise optional. Scoped test uses TestCase and existing grants: executive and support customer access, executive private fields; executive department (non-executive role) sees assigned queue only, support manages all. Finance, engineering, AI, marketing, ordinary and suspended denied customer routes. Specialist access smoke tests preserve existing grants.
Concurrent TransactionTestCase uses committed fixtures, independently authenticated clients, thread-local DB connections, barrier start, 1/5/10/20 workers, 5 rounds per worker, five requests per round (directory, email, photographer filter, two detail routes). Alternate support/executive roles, shared target accounts to stress audit writes. Sessions outside measurement; connection initialization inside measured request as applicable. Each level expects two audit events per worker per round; compare exact actor/target deltas. Structural failures (status, instrumentation, audit mismatch) fail test; latency reported, not enforced in baseline. Throughput is in-process closed-loop Django test-client throughput, not HTTP/network/browser production capacity. Scoped test and concurrent fixture setup are separate. Default moderate, optional enterprise; no extended benchmark yet. No raw SQL/parameters emitted. Django may log synthetic route IDs on expected denials.
Windows CMD:
```cmd
set IW6_SCALE=moderate
set IW6_SCOPED_SAMPLES=10
set IW6_CONCURRENT_ROUNDS=5
python manage.py test apps.internal_ops.iw6_concurrency_acceptance.ScopedEmployeeAcceptance --settings=config.settings_test --noinput > iw6-scoped-moderate.log 2>&1
python manage.py test apps.internal_ops.iw6_concurrency_acceptance.ConcurrentCustomerAcceptance --settings=config.settings_test --noinput > iw6-concurrency-moderate.log 2>&1
```
Run separately for independent database setup and cleanup. Review both results before enterprise. Clear variables after use. No production changes. Baseline target mean 250ms/p95 400ms for authorized sequential reads; proposed query budgets 10 list/15 detail. Concurrency budgets to be finalized from evidence. 

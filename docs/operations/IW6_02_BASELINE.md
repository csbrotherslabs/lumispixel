# IW6.2 — Baseline acceptance
Explicit local PostgreSQL test module, no production changes. Reuse IW3 synthetic fixtures and IW5 execute_wrapper. Baseline records target attainment without failing on latency: baseline is evidence, not final acceptance. Structural assertions are mandatory. Existing route budgets proposed: directory <=10 queries, detail <=15, mean <=250ms, p95 <=400ms. Final gates include support actor, concurrency, browser, cold connections, realistic heterogeneous fixtures and extended scale; not certified by this harness.
## Windows CMD
```cmd
git switch feat/iw6-customer-photographer-operations
git pull --ff-only origin feat/iw6-customer-photographer-operations
python -m compileall -q apps/internal_ops
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
set IW6_SCALE=moderate
set IW6_EXPLAIN=1
set IW6_SAMPLES=30
python manage.py test apps.internal_ops.iw6_baseline_acceptance --settings=config.settings_test --noinput > iw6-baseline-moderate.log 2>&1
set IW6_SCALE=
set IW6_EXPLAIN=
set IW6_SAMPLES=
```
Review full log and exit code. Enterprise mode explicitly seeds 100k accounts, 10k workspaces, 1M global audit rows; extended 1M/100k/10M is opt-in and resource intensive. Do not run extended until moderate/enterprise evidence and local capacity reviewed. First measured request is not cold DB; SQL execution timings exclude some fetching and ORM work. EXPLAIN SELECT only in local test database; no SQL, bind values or conditions emitted. Heavy owner fixture adds 5k galleries, 5k audit rows, 500 tickets. Baseline uses superuser, synthetic homogeneous profiles with selected edge cases, no historical snapshots, no actual concurrency. Existing routes only; future routes measured after implementation. No performance claims until owner results.

# IW5.14 enterprise performance optimization

## Owner evidence before optimization
IW5.13.9 final 68 focused (37.844s), browser 1 (26.680s) after unique department region label fix, internal 272 (304.189s), moderate 1 (16.932s), full 1 (138.239s) all OK, 343 overlapping successful executions. Full mode explicitly confirmed: 100k customers, 10k workspaces, 1M seeded audits, 400 historical days, 37,255 snapshots, capture 1032.86ms. Small p95 35.389/41.160/49.205ms; full 782.770/828.686/874.988ms at 7/30/90 days. Full means 675.857/699.365/758.491ms. Previous request query instrumentation yielded zero; cannot certify request budget from that evidence. Target mean <=250ms and p95 <=400ms.

## Changes and limits
Bounded scoped audit count uses ordered matching PKs limited to 1001 before COUNT; exact <=1000, otherwise 1000+ explicitly labeled. Existing full audit workspace, event writing, security predicates, half-open local date, recent eight rows unchanged. Large same-day audit fixture is likely costly, not a measured root cause yet. Rare scoped matches may still scan many rows. No index/cache/schema/infrastructure changes. Currency dimensions indexed once in Python; semantics unchanged. No template payload reduction beyond count label: defer until measurements justify. Two new tests exercise cap, restricted scope, threshold and day boundaries. No local execution by assistant.

Benchmark connection.execute_wrapper measures actual cursor execution independent of reset_queries. Requires 1–15 statements, one snapshot SELECT, one audit count, one audit read, one audit write for superuser test request. IW5_PROFILE groups timings; SQL execution time excludes some row fetching/ORM/template work, residual not a pure template timer. IW5_EXPLAIN=1 runs EXPLAIN ANALYZE BUFFERS on captured SELECTs in isolated synthetic DB only, emits structural nodes without SQL/parameters/conditions. Plan sampling before warm timings can warm caches; no direct remote comparison certification. Strict opt-in enforces mean/p95 after all six measurements. No production logging/profiling enabled.

## Local Windows CMD
```cmd
git switch feat/iw5-executive-dashboard
git pull --ff-only origin feat/iw5-executive-dashboard
python -m compileall -q apps/internal_ops config
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw5_intelligence apps.internal_ops.test_iw5_operational apps.internal_ops.test_iw5_history apps.internal_ops.test_iw5_dashboard apps.internal_ops.test_iw5_acceptance --settings=config.settings_test --noinput
set IW5_SCALE_FULL=1
set IW5_EXPLAIN=1
set IW5_STRICT_LATENCY=1
python manage.py test apps.internal_ops.iw5_scale_acceptance --settings=config.settings_test --noinput
set IW5_SCALE_FULL=
set IW5_EXPLAIN=
set IW5_STRICT_LATENCY=
```
Expected focused 70. Send IW5_PROFILE, IW5_PLAN, IW5_SCALE, IW5_BENCH records even if strict gate fails. Then full internal regression (expected 274), browser (1), moderate scale (1). If budget fails inspect actual query groups first. If latency remains over target, investigate audit plan, snapshots and application processing; no blind index/pool changes. Separate real staging topology, worker recovery, concurrency, manual accessibility and inherited release gates remain outstanding. Draft PR #1189 stays unmerged. No new migration.

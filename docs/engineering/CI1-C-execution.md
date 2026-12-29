# CI1 Batch C — Database setup, caching and parallel execution

Baseline a476a2a4. No nightly job or new trigger. Batch B remains advisory. No planning output controls a gate. The 5–10 minute routine dev and 15–20 minute comprehensive main targets are future acceptance criteria.

## Execution graph

The three existing Django CI check names are now final jobs. Each runs even after a dependency failure and explicitly rejects any dependency result other than success. The PostgreSQL 16 display name remains unchanged for compatibility with protection, while its two lanes run PostgreSQL 18. Both still verify the database version. The separate required-check poller remains unchanged for now.

| Required check | Independent work |
| --- | --- |
| PostgreSQL 16 first-class test suite | Focused contracts, migration and performance evidence on one runner. Full discovery with PostgreSQL skip enforcement on another. |
| P3 Playwright Chromium golden paths | Client galleries, public site, onboarding and studio journeys on one runner. Internal workspace journeys on another. Each runner migrates and collects static files. |
| Django tests (fast SQLite feedback) | Focused contracts plus three full-discovery partitions on isolated runners. The final job checks coverage. |

No database state, Redis data, generated assets, credentials or test results are cached. OS, architecture, resolved Playwright version and requirements digest key the browser cache. Installation including OS dependencies still runs on a hit. Semantic and media jobs now cache pip downloads. Both media lockfiles key npm downloads. Clean npm installs still run. Existing Django pip cache remains.

## Consolidation and evidence

Ten focused SQLite invocations become three. Six IW10 no-skip invocations share one database lifecycle and IW14–16 share another. The original IW10 processing run has a different skip policy and stays separate. Performance baselines, concurrency, migrations and browser isolation remain separate. The full suite still runs on both backends. Static checks and fixture builds use their original settings.

The grouped SQLite logs and artifacts are now iw10-sqlite and iw14-16-sqlite. IW10 processing retains its separate artifact. Full SQLite logs use sqlite-regression-0 through -2. Review downstream log consumers during acceptance. Comparing old and new explicit Django label sets preserved 102 distinct labels and removed six repeated references. Label counts are not runtime test counts.

Each shard discovers the complete Django suite and selects whole modules using SHA-256 modulo three. The fixed salt 7 was chosen from a small offline comparison using job 162390331221. Approximate module weights from successive verbose log timestamps totaled about 13, 13 and 14 minutes per partition before setup and teardown. These are historical estimates, not measured CI results. Changing test mix can introduce skew.

The runner emits a manifest only on success. Each report includes the candidate SHA, complete inventory digest, selected IDs, shard index and number run. The final gate requires every shard, no duplicate IDs, matching digests and exact union coverage. The normal skip evidence check runs independently on each log. A failed artifact download is a failure. For an expired manifest rerun all jobs. Do not bypass verification.

## Local evidence and acceptance

- Python 3.12.16, Django 5.2.20. Run python -m unittest discover -s scripts/tests -p 'test_ci1_*.py' -v and python scripts/verify_required_ci_contract.py.
- Tests use real isolated Django SQLite discovery with three modules in three fresh processes and verify failed inventory cases. Local YAML parsing, shell syntax, dependencies, trigger comparison and five negative guard probes passed.
- No hosted CI or full application regression run in this batch. Check runner capacity, cold and warm caches, skip reasons, missing artifact failures, aggregate status on cancellation, order dependencies and parity against the unsharded suite at acceptance. Increased job concurrency can increase billed minutes or queue time.
- Rollback by reverting the Batch C commit as a unit. Keep Batch B in shadow mode. No database rollback required.

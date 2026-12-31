# CI1 Batch A — LumisPixel workflow audit

29 December 2026 · Baseline dev @ 79a4e7420d1944a5be5ecf5a621c36e27fc8cea9 · Documentation only

## Decision

Start with repeated test execution and short-lived PR feedback. Keep the existing required checks during shadow evaluation. No new selection rule should certify a merge until compared with full results. Preserve the full release checks on main. Inspect effective GitHub rulesets before renaming or retiring any check.

## Scope and trigger inventory

Seven workflow definitions referenced by scripts/verify_required_ci_contract.py were inspected. Six workflows produced nine jobs in the sampled release candidate. This inventory covers the required CI contract, not unrelated automation or a live branch-protection export.

| Workflow file under .github/workflows | Event scope | Observed job time for PR 1226 |
|---|---|---|
| django-tests.yml | PR to dev, main or publishing branch, push dev | SQLite 56:30, PostgreSQL 24:16, Playwright 23:56 |
| p2-operations-reliability.yml | Same | Migration/restore 1:36, operational contracts 1:21 |
| required-ci-contract.yml | Same, waits on PR only | Required CI Contract 44:12 |
| semantic-search-integration.yml | Same | Semantic contracts 2:27 |
| media-worker-contracts.yml | Same | Media contracts 0:30 |
| email-architecture.yml | All PRs, push dev or main | guard 0:09 |
| upstream-migration-rehearsal.yml | Conditional PR to dev from feat/photographer-website-publishing or guarded manual dispatch | PR 1175 legacy migration rehearsal, outside sample |

Publishing branch means feat/photographer-website-publishing. The aggregator checks eight named jobs plus the conditional rehearsal for that source branch. The displayed PostgreSQL 16 job runs postgres:18. Preserve the public name pending a coordinated protection migration. Django already uses pip caching. Django and P2 disable cancellation of in-progress runs. The aggregator already cancels superseded PR runs.

## Timing baseline

Four successful Django PR candidates on 29 December, including two related dev to main promotions. Times are rounded first-to-last timestamp spans in GitHub job logs. They exclude queue time and cannot be summed as elapsed PR duration. Small, related sample. No claim about repository-wide percentiles or billed minutes.

| PR / candidate | Django run | SQLite | PostgreSQL | Chromium | SQLite full test runner |
|---|---|---:|---:|---:|---:|
| 1223 / 53c1b01 | [52450466061](https://github.com/csbrotherslabs/lumispixel/actions/runs/52450466061) | 44:55 | 25:11 | 30:37 | 31:25 |
| 1224 / ad22f08 | [52460078007](https://github.com/csbrotherslabs/lumispixel/actions/runs/52460078007) | 44:26 | 34:57 | 26:50 | 31:06 |
| 1225 / cefbbe7 | [52481854156](https://github.com/csbrotherslabs/lumispixel/actions/runs/52481854156) | 54:09 | 29:55 | 23:07 | 38:08 |
| 1226 / 6bbdf0a | [52491434852](https://github.com/csbrotherslabs/lumispixel/actions/runs/52491434852) | 56:30 | 24:16 | 23:56 | 39:49 |

SQLite was longest in all four runs. Median job span about 49:32. The full SQLite runner alone used about 70% of that job in each sample. Even removing every preceding step would miss a 10-minute target. PostgreSQL and Chromium also exceeded 20 minutes in every sample. Optimize the three lanes together.

## Evidence of repetition

For PR 1226, split verbose log output at the last full-suite command. Match distinct test method plus parenthesized apps.* identifiers on both sides. This is a lower-bound text comparison, not proof that fixtures, assertions, outcomes or evidence requirements are interchangeable.

- SQLite job 162390331221 repeated 350 of 350 matched focused identifiers in the later suite. PostgreSQL job 162390330747 repeated 393 of 412. Retain unmatched acceptance, concurrency, scale and migration coverage. Check skip reasons per backend before consolidating.
- Both full runs reported 2,751 tests. They shared 2,672 matched identifiers. PostgreSQL runner time was 8:54 versus SQLite 39:49. Backend-specific behavior matters even with identical names. Profile the longest SQLite tests before deciding which portable cases need both engines on every PR.
- Default test database creation messages appeared 12 times on SQLite, 22 on PostgreSQL and 21 on Chromium in each sampled run (PR 1226 Chromium job 162390331236). Group compatible invocations and preserve isolation for destructive migration rehearsals, parallel transactions and evidence-producing suites. Counts do not measure setup cost directly.
- PR and dev push triggers overlap. Compare head, base, tested tree, event and environment before treating any runs as redundant. Keep integrated-candidate validation on base changes. Never reuse a prior green head result alone.

## Gate reliability investigation

[Contract job 162390330411](https://github.com/csbrotherslabs/lumispixel/actions/runs/52491434801/job/162390330411) emitted 171 waiting messages. It polls every 15 seconds for up to 135 minutes, querying merge and head checks. The prior 502 on PR 1223 illustrates transport failure risk. Waiting occupies a runner concurrently with tests. Eliminating polling alone cannot remove 44 minutes from the critical path.

Both this job and [SQLite job 162390331221](https://github.com/csbrotherslabs/lumispixel/actions/runs/52491434852/job/162390331221) logged checkout 6bbdf0a. Contract logs show SQLite pending at 10:13:39 UTC and all gates passed at 10:13:54. SQLite logs end at 10:26:01. Reconcile attempt IDs, duplicate names, candidate associations, timestamps and check-run provenance before trusting a replacement gate. This discrepancy does not establish a bypass. No live ruleset changes were made.

Additional job evidence for PR 1226: P2 run 52491434779, semantic 52491434715, media 52491434837, email 52491434899. For reproduction, open each run's job log, compare first/last timestamp, count default database creation lines and read the final Ran N tests in T summary.

## Batch B proposal and acceptance criteria

1. Measure queue and execution time separately on at least 20 more PRs spanning docs, frontend, domain and shared changes. Capture attempts and cancelled jobs. Establish baseline p50/p95, runner minutes and failure categories.
2. Build an impact classifier in report-only mode. Map changed files to tests and shared dependencies. Unknown files, missing diffs, workflow edits, dependency changes, auth, shared settings and migrations require broad validation. Keep core privacy and access checks for gallery work.
3. Compare proposed selections with actual full-run failures. Every missed failure blocks enforcement. Prototype grouped tests and measure saved runner minutes, skipped tests and preserved evidence. Target 5–10 minutes for narrow PR feedback, subject to measurement.
4. Preserve mandatory check names and update the contract verifier alongside any future workflow restructuring. Prefer an explicit job dependency graph with a final always-evaluated result. Fail on missing, cancelled, failed or unexpected skipped jobs. Validate stale attempts, changed bases, forks and the publishing exception.
5. Approved revision: use on-demand comprehensive regression and full main PR qualification. No nightly CI. Target 5–10 minutes for routine dev PRs and 15–20 minutes for main PRs. Keep rollback to full CI available. No changes to production, SS1.B, schedules, protections or workflow YAML in Batch A.

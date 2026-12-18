# IW15 Batch G — Enterprise Hardening & Final Acceptance

2026-12-18. Owner reported IW15.7.3 complete browser acceptance (1/1,
17.867s, exact local SHA/screenshot artifacts not supplied) and explicitly
directed Batch G. Verified feature parent
`cf8b13b32dab966003aa5518f18dd48c6f6b4c59`, nine commits ahead of dev
`f7610027c83d65d122117fdb97f4808f7cba8574`, zero behind, no open IW15 PR.
Continue `feature/iw15-enterprise-reporting-center`. No merge, deployment,
live scheduler, live capture, external delivery, grant change or new schema.

## Hardening and regression

- Move the existing post-render bounded evidence-digest comparison inside the
  transaction's schedule/request/run publication fence. Reauthorize after
  that read and recheck lease expiry immediately before creating the artifact.
  Stale evidence cannot publish merely because a worker waited for a lock;
  revocation is terminal, changed evidence retryable, expired leases fenced.
  No rendering/queue/provider calls in that transaction. No global snapshot
  lock or claim that revocation after the final check recalls a disclosure.
  Existing download re-observation, checksum, owner and source gates remain.
- Add integration regression for evidence change after rendering, identity
  revoked during the final read, and an actual retained cohort shrinking below
  minimum: old export denied, new CSV suppressed including coverage, time,
  lineage and value. Existing formula safety, privacy, capability, scope,
  exact amounts, retry, local email and disabled production tests unchanged.
- Explicit PostgreSQL races: two real independent connections compete for
  same owner admission and claim, then publication (single request, attempt,
  artifact, success audit). Two schedule creators/scanners yield one
  immutable occurrence; pausing its schedule before publication prevents
  publication. No SQLite substitution or skip for the explicit lock gate.
- Isolated migration rehearsal downgrades the disposable test runner DB to
  0040, seeds a historical admitted request/running attempt, upgrades to
  0041, verifies preservation, defaults, constraints and indexes, and restores
  current migration state in finally. Existing CI clean migration and drift
  checks unchanged. This is not a backup/restore of production data; do not
  reverse the live schema. A separate sanitized backup/restore drill and
  operator retention/rollback policy remain rollout prerequisites.

## Synthetic scale and evidence

- Explicit PostgreSQL browser-independent in-process rendered Django GET/POST
  workload: 1k/100k private artifact metadata with 1-byte synthetic payloads,
  100/10k schedules, 400 days of retained synthetic measured history, 100k/1M
  additional **unselected definition-version historical snapshots**. These
  intentionally out-of-scope noise rows exercise indexed selection and are not
  valid business facts or a production data quality measurement. Correct
  registration total and bounded metadata list checked; assert no payload
  selection for library. ANALYZE isolated tables, 2 warmups and 20 samples per
  endpoint/scale, p50/p95/query count logged, query growth <=2.
- Original p95 budgets retained: individual preview <=750ms, executive
  overview <=500ms, library <=350ms, admission acknowledgment <=300ms.
  Actual rendered request includes middleware, authentication and templates
  but excludes browser/network. Actual supported 92-day GR01 render budget:
  PDF <=10s, XLSX <=30s, CSV <=60s. Existing 3,500-row/2MiB safety bounds are
  retained; discovery's proposed 10k Excel and 100k CSV row outputs are not
  supported by this intentionally bounded policy. Do not certify them or
  raise limits without a separate design and review. This is not mixed
  workload, cold-cache, ingestion, worker throughput or large-payload storage
  capacity validation. No measured endpoint or throughput result yet.
- Existing Django workflow triggers, jobs, required contexts, steps and
  security/performance budgets remain as-is. Added explicit no-skip IW15
  functional suite in both DB jobs, PostgreSQL race/migration and scale gates,
  real Chromium browser gate (six views, five widths, both themes), logs and
  screenshots retained for 14 days. No workflow dispatch or PR during local
  implementation; feature branch push does not trigger Django CI.

## Local acceptance commands

Run only with `config.settings_test` and disposable local DB. Record exact
`git rev-parse HEAD`, database backend/version, logs and timings. Run the
functional suite on both SQLite (`LUMISPIXEL_TEST_SQLITE=true`) and PostgreSQL
(`LUMISPIXEL_TEST_SQLITE=0`); PostgreSQL required for the explicit lock,
migration and scale gates.

```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw15_foundation apps.internal_ops.test_iw15_business apps.internal_ops.test_iw15_finance_resources apps.internal_ops.test_iw15_operations apps.internal_ops.test_iw15_execution apps.internal_ops.test_iw15_workspace --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw15_concurrency_acceptance apps.internal_ops.iw15_migration_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw15_scale_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw15_browser_acceptance --settings=config.settings_test --noinput
```

Set IW15_BROWSER_ARTIFACT_DIR in local environment and inspect captures in
both themes at all widths. Inspect PDF content visually. Review all required
CI jobs/checks on exact candidate, no skips in explicit gates, no migration
drift, no unresolved regressions; preserve sanitized artifacts. CI authorization
and merge approval remain separate. Do not equate a passing owner local
test with independent exact-SHA CI evidence.

## Privacy, operations and rollout

The threshold-based linked-cohort gate suppresses small denominators and
does not export linked daily trends; it does not prove immunity to
overlapping-window differencing, small numerator/complement inference,
auxiliary-data linkage, previously downloaded files or cross-version
comparison. Before any live processing/delivery approval require documented
privacy review and retention/backup policy, appropriate complementary
suppression/query policy, source deletion and stale-artifact tests, approved
production source coverage and provider/recipient policies. Do not claim
general anonymity or activate live schedules, jobs, mail or exports from
this milestone. Roll back compatible application code without reversing
additive live migrations or destroying existing rows; halt on failed gates.

## Implementation validation

Python compileall passed for all five changed/new Python modules. Parsed old
and new workflow YAML: identical top-level configuration, job IDs/properties
and all original steps in the original order; 4 PostgreSQL, 2 browser and 2
SQLite steps added. Six direct checks against the actual fenced publication
function with isolated dependency doubles passed (success, changed evidence,
revocation, denied read, lease expiry, invalid payload). Not Django/DB or
actual concurrency proof. The selected source workspace does not contain a
full checkout/Django runtime; no independent run of new database tests,
benchmark, migration gate or full browser acceptance in this turn. Owner's
prior browser pass remains historical evidence. Status: implementation
candidate, validation pending. No remote CI, merge or deployment.

### Owner-reported local acceptance — 2026-12-18

Owner supplied six successful test summaries after Batch G implementation:

| Reported run | Test cases | Time (s) | Status |
| --- | ---: | ---: | --- |
| Functional regression run 1 | 78 | 11.029 | OK |
| Functional regression run 2 | 78 | 11.053 | OK |
| Functional regression run 3 | 78 | 13.329 | OK |
| PostgreSQL concurrency/migration gate (inferred from sequence/count) | 3 | 15.958 | OK |
| Scale gate (inferred from sequence/count) | 1 | 113.518 | OK |
| Browser gate (inferred from sequence/count) | 1 | 18.565 | OK |

239 successful test executions, including repeat regression runs, in 183.452s.
These are owner-reported summaries, not independently executed or 239 distinct
tests. Remote branch parent verified at `b02915a58ce2a4c853259a55af8acfda7e7046b9`, ten
commits ahead of dev, zero behind, no open IW15 PR. Exact local checkout SHA,
commands, database/version for each run, system-check/migration drift output,
IW15_SCALE/IW15_RENDER JSON and screenshot/PDF visual evidence were not
supplied; do not infer specific measured p95 values from overall duration.
The scale test passed according to the provided summary; the actual benchmark
measurements remain to be captured/reviewed during final CI.

Status: targeted local test summaries passed; final exact-candidate CI
authorization and evidence review remain pending. This documentation-only
update does not modify runtime code, tests, workflows, merge or deployment
state. No change to production-activation blockers.


### Integration with accepted IW14 baseline — 2026-12-18

Owner explicitly authorized integration and final CI acceptance. Original IW15
head `a48ff37be539ebbaad804af413e3589dfc3a145c`; updated dev `b9d28c5b2cbdd2a37b679062a7dc9c2637b30f12` (IW14 premium follow-up PR #1200).
The common ancestor was `f7610027c83d65d122117fdb97f4808f7cba8574`.
The two feature histories share only the engineering status document as a
modified file; merge the status records, preserve every IW14 code/test/asset
file exactly from accepted dev and every IW15 runtime/test/workflow file exactly
from its locally accepted candidate. The existing shared history reader retains
its authorized bounded call signature used by IW14; full integrated CI will
exercise both workspaces, all previous regression suites and IW15 no-skip gates.
No feature rebase, permission change, schema alteration beyond the existing
IW15 migrations, test relaxation, live deployment, or delivery activation.
The final candidate is the two-parent integration commit. CI authorization is
now granted. Final acceptance is pending, with separate explicit merge approval
required after successful CI and evidence review.

### Integrated CI navigation-contract correction — 2026-12-18

PR #1201 integration candidate `6e00036ce75337e939cdd23a99e0d663a8d36cd3`
failed Django CI run 50268635328 at the existing IW14 regression stages:
SQLite job 155044994825 (34 tests, two failures) and PostgreSQL job
155044995320 (36 tests, two failures). Both failures were
`test_leadership_navigation_precedes_operations` and
`test_shared_shell_accessibility_contract` in `tests_sidebar.py`: the
pre-IW15 assertions require a disabled, coming-soon Reports entry, whereas
IW15 intentionally provides a real, capability-gated Reporting Center link.
Production Readiness run 50268635322 failed its dependent mandatory-gate
check; Chromium golden paths job 155044995506 succeeded, including the IW15
Reporting Center browser acceptance step. The IW15 SQLite regression and
PostgreSQL reporting, concurrency/migration and scale steps were skipped after
the earlier regression failures. No exact-head database/scale acceptance.

Replace only the obsolete navigation expectations with exact enabled-link,
accessible-name, leadership-order and active-location assertions; retain all
other shared shell assertions. Command Center Quick access now uses the same
Reporting Center route/name and existing module-access filter as the sidebar
instead of showing a stale disabled Reports card. Extend the existing module
matrix to assert reporting route authorization and both navigation surfaces
for permitted departments and denied HR/marketing roles, and update the
Command Center module contract. No grant, route, feature flag, reporting
execution, schema, workflow, contrast or alignment changes. Final acceptance
requires the corrected exact head to pass all original gates without skips;
separate merge approval remains required.

### Integrated browser alignment correction

Owner authorized a scoped correction after the 1440px Growth overview browser assertion reported a 1.40625px bottom-edge difference (1px budget). Normalize filter wrapper box geometry and prevent control transitions/transforms from shifting the shared bottom alignment. Existing height tokens, responsive grid, focus and authorization remain intact. Exact cause not independently reproduced; full Chromium acceptance remains required. No test or workflow changes.

### Second integrated browser correction

Owner reported the same desktop assertion failing at 1.15625px after the first correction. Desktop filters now place labels and controls in explicit shared parent grid tracks, with fixed token-sized control row and scoped geometry overrides; narrow layouts remain unchanged. No test relaxation. Exact browser reproduction unavailable; CI must validate this candidate.

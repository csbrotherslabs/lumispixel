# IW16 Batch F — Enterprise performance, security and integration hardening

2026-12-18. Owner reported E browser retest 2/2 passing (51.439s) after
correction, and authorized F. Feature parent
`dce6e713d4dd61a1e31ddd8d03edf79d42533de6`; dev verified unchanged
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`; no open feature PR.
Continue feature/iw16-enterprise-workspace-integration. No discretionary
CI run, PR, merge, deployment, production activation or provider activity.

## Corrections and preserved boundaries

- The shared active-attempt guard previously accepted a matching unfinished
  running attempt even when a second unfinished attempt existed. Require exactly
  one unfinished history row matching the claimed positive number and running
  outcome. The narrow, limited (two rows) query uses the existing parent FK
  index under the same parent row lock, no new round trip. Both platform and
  workflow direct execution and stale recovery inherit the check. Contradictory
  evidence retains all original rows and quarantines as outcome unknown;
  no handler, automatic replay, invented completion or reset. Finished older
  attempts remain valid history. No external-effect exactly-once claim.
- Priority section scope validation and its freshly authorized read now
  precede successful dashboard access evidence and employee access timestamp.
  Invalid scope or revoked identity during read no longer records a successful
  priority access. Valid accesses add a minimal allowlisted section marker,
  not source identity, scope inputs, configuration or payload. Preserve domain
  ownership, independent source checks, no-store, GET/HEAD-only and overview
  path. Test previously presented links after ticket queue/assignment and
  restricted case reassignment; no new capabilities.
- Preserve IW1–IW15 regression gates, independent approval, resource/ledger
  invariants, scoped exports, retention/hold and delivery policies. No new
  schema, package, activation, cache, queue, task or new domain service.
  No new index without real planner/timing evidence. CASE severity ordering
  can still scan/sort qualifying active rows; a LIMIT is a projection bound,
  not a guarantee of a bounded scan.

## Acceptance gates
Existing owner approval and isolated test settings are required; do not use
actual data. Explicit PostgreSQL race/scale suites fail on SQLite, never skip.

| Gate | Measurable requirement |
| --- | --- |
| Integrated authorization | Previously shown support and IW13 case links independently reauthorize after record reassignment; invalid/denied new priority read leaves no successful section-access event; source payload never displayed |
| Execution integrity | Two actual PostgreSQL connections race worker and scanner in both engines (healthy/contradictory evidence); zero or one synthetic committed effect depending on winner, one history row, fenced old attempt, no replay of uncertain outcome |
| Recovery reconciliation | Two concurrent limited scans process 12 healthy stale claims once; measured ten-row scan <=34 SQL statements (selection, transaction framing, bounded evidence and two writes per row) |
| Overview | warm rendered in-process GET p95 <=400 ms, <=15 queries, retained stock value |
| Operational attention selectors | superuser visible and engineering mine, p95 <=250 ms, <=15 queries, at most five projected items per source, sentinel, raw payload exclusion |
| Integrated priorities | rendered admin visible/engineer mine p95 <=500 ms, <=30 queries (15 selector + 15 existing shell allowance), scoped content |
| Governance | rendered read p95 <=500 ms, <=15 queries, no-store |
| Scale growth | maximum queries at large scale no more than baseline +2; log p50/p95/max queries, review PostgreSQL plans |
| Migration / regression | unchanged clean migration, schema drift and historical IW15 PostgreSQL migration rehearsals; all existing required gates, no new migration |

Explicit scale: 1,000/50,000 synthetic support tickets and approvals each;
20% active, half of active records assigned/owned by engineering. 200/10,000
synthetic finding rows (20% open), small examples in other priority domains,
one retained measured snapshot. Findings are projection fixtures, not real
linked business work. Deterministic references, no live providers/schedulers.
ANALYZE isolated tables, two warmups, 20 samples per operation/scale, measured
in-process request including Django middleware, session, template and validation
overhead; no network/browser transfer. EXPLAIN ANALYZE (BUFFERS, JSON) on
bounded ticket/approval/finding SELECTs outside timed samples; sanitized node
types, index names, rows, loops, buffer counts and execution time only, no SQL
or sensitive data. Existing IW3/IW5/IW9/IW14/IW15 load and domain budgets
remain mandatory; new test is warm and single-threaded, not mixed workload,
cold cache, production hardware capacity or real provider validation.

## Local validation
Six changed/new Python modules compiled. Workflow YAML parsed and verified
identical top-level settings, jobs, job configuration, and original steps in
original order; four PostgreSQL, two browser and two SQLite steps added.
Nine independent isolated SQLite ORM checks of actual revised helper:
zero/nonpositive, one current, finished historical, wrong number,
contradictory outcome, finished current, two running, other unfinished;
one query maximum with LIMIT 2, zero for nonpositive. These use a minimal
synthetic model rather than the full repository. No local checkout available
in scratch; full Django application, PostgreSQL, query-plan, migration,
latency and browser rerun evidence not yet obtained. No measured p95 claimed.

Run in the existing local checkout on the exact candidate. Record
`git rev-parse HEAD`, backend/version, output and IW16_SCALE/IW16_PLAN lines.
Use isolated `config.settings_test` and test database only. Run the functional
suite once on SQLite and once on PostgreSQL, via
`LUMISPIXEL_TEST_SQLITE=true` / `LUMISPIXEL_TEST_SQLITE=0`.
```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw16_priorities apps.internal_ops.test_iw16_controls apps.internal_ops.test_iw16_navigation apps.internal_ops.test_module_access apps.internal_ops.tests_sidebar apps.automation.test_iw12_execution.ExecutionFoundationTests --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw16_concurrency_acceptance --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw16_scale_acceptance --settings=config.settings_test --noinput
```
Last two commands require PostgreSQL. No production data, test skip or lower
budget substitution. No browser/UI code changed; unchanged IW16 and IW4
browser tests explicitly included in final CI alongside all historical gates.
Capture IW16 screenshots via established artifact directory. CI definitions
only, trigger policy intact; CI dispatch/PR deferred until owner approves G.
Batch G must review exact-candidate full CI, all non-applicable skip reasons,
migration and recovery evidence and operational readiness risks. Actual
sanitized backup restoration, RPO/RTO, provider/configuration, privacy policy,
emergency access, independent monitoring and rollback exercises and production
activation remain separate approvals. No merge without explicit authorization.

## Owner test evidence and approval refinement follow-up (2026-12-18)
Owner reported 53/53 functional (45.572s), 1/1 scale (31.718s) and
2 concurrency tests with one setup error (8.063s). No local SHA/version or
IW16_SCALE/IW16_PLAN values supplied. The traceback confirms the second
race test failed in setup because the migration-seeded Free billing plan
was flushed; this is not a demonstrated race failure. The isolated setup
now provisions the required catalog row before creating a photographer
profile. Race assertions remain unchanged. The owner authorized the
narrow approval UI refinement in parallel; see [E.1](iw16-batch-e1.md).
Re-run both race tests on PostgreSQL and the affected approval functional
and browser checks on the updated candidate. Earlier F results describe
the prior candidate, not the new one. Final acceptance/CI remains pending.

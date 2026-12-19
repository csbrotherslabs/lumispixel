# IW17 Batch E — Independent enterprise observability and operational monitoring validation

Date: 2026-12-18. Owner approved Batch D and progression to E on the
existing `feature/iw17-enterprise-security-performance-validation` branch.
Verified entry HEAD `6af2ace6beda42d5c8be533f6f72ed568daa0785`; dev
`597c5a004863c7c5b145f2a07c244c3d92b4cec7`. No merge, PR, CI dispatch,
production activation, provider delivery, external network probes or
scheduler changes authorized. Batch D's 112 passing owner-reported
executions include the synthetic logical restore; they do not establish
production recovery readiness. Preserve the Batch C 12-user Command
Center/Reporting latency findings for F.

## Ten consolidated validation subtasks

| Scope | Evidence and contract |
| --- | --- |
| E.1 Independent signal inventory | Reuse IW11 registry, version, configured state, source and freshness; do not conflate public readiness, liveness, broker connectivity, worker replies or scheduler heartbeat. |
| E.2 Collector failure-domain boundaries | Extract existing sampling cycle for isolated deterministic tests; no web, broker or database dependency in the collector itself. Actual app/OS/host separation remains a staging gate. |
| E.3 Durable spool and backpressure | Reopened SQLite spool, exact-body replay with fresh HMAC, bounded eight-event delivery, expiry/overflow counts, permanent rejection vs transient retention. Add pending count, drained status and oldest pending age separately from batch delivery success. |
| E.4 Authenticated ingress and rotation | New Django tests exercise real secure test-client signed ingestion, lost acknowledgment, duplicate, source separation, and changed credential with unchanged replay identity. Preserve generic response and existing admission quota. |
| E.5 Honest capacity and freshness | Provider pool denominator, reject impossible/foreign metrics, preserve newer evidence on delayed replay, stale state, neutral/unknown and recovery thresholds; do not infer cluster or provider capacity. |
| E.6 Governed incident life cycle | Independent outage observations open severity-specific incidents after distinct failures, deny premature resolution, verify fresh successive recovery before closure; reuse existing assignment, scope, deduplication, maintenance, escalation and concurrency tests. |
| E.7 Reliability history | Reuse existing bounded slot aggregation, missing/unknown semantics, retention of linked evidence, scope, query and scale acceptance. No new history schema or extrapolated SLA. |
| E.8 Safe diagnostics | Strengthen existing logging filter for multiword authorization values and cookie lists, quoted sensitive assignments, standard rendered exception/stack text; preserve valid bounded correlation IDs, replace unsafe characters and reset context. |
| E.9 Independent alert/heartbeat | Test independently failed or successful ingestion, relay and heartbeat, transition notification retry/deduplication and synthetic CDN hash rejection. Actual dead-man expiry and external alert receipt require owner-authorized staging. |
| E.10 Consolidated acceptance/handover | Targeted tests below, canonical collector documentation and engineering snapshot; preserve mandatory existing final exact-candidate CI, no discretionary actions. |

The collector's JSON fields are additive; existing success/exit status remains
unchanged. A successful eight-event delivery batch may leave a backlog;
operators must inspect `spool_drained`, `pending_count` and
`oldest_pending_age_seconds` independently of `evidence_delivery_ok`.
The oldest age is null for an empty spool. No raw evidence, credentials,
destinations, provider responses or customer identifiers are added to output.
The log filter is best effort for known assignments and the configured
standard Python formatter. It is not a substitute for safe structured logging,
and does not certify arbitrary custom formatters, raw unlabelled secrets,
third-party log sinks or provider logging. Correlation IDs are not user identity
or authorization. Existing valid ASCII token-style IDs are preserved up to
128 characters; malformed values receive generated IDs. No schema or
settings/workflow change.

## Local acceptance commands (Windows CMD)

Use the existing isolated test settings, test database and local Redis.
No production settings or provider credentials. Confirm branch/HEAD first.

```
git branch --show-current
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_collector apps.internal_ops.test_iw17_log_safety apps.internal_ops.test_iw17_observability apps.core.test_operations_observability --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.tests_system_monitoring apps.internal_ops.test_iw11_monitoring_foundation apps.internal_ops.test_iw11_dependency_monitoring apps.internal_ops.test_iw11_external_monitoring apps.internal_ops.test_iw11_incidents apps.internal_ops.test_iw11_reliability apps.internal_ops.test_iw11_workspace apps.internal_ops.test_iw11_hardening apps.internal_ops.test_iw11_release_acceptance --settings=config.settings_test --noinput
```

Run focused new tests and existing IW11 suite once, not unrelated repeated A–D
gates unless a relevant contract changes. Retain IW11 scale, browser and
baseline acceptance for the final authorized CI and applicable exact
candidate checks. No weakening existing assertions or budgets. Share
sanitized summaries, exact local SHA and any skips/failures.

## Actual checks and limitations

All five touched/new Python modules compiled. Scratch stdlib suite:
10/10 passed (six collector and four logging tests; no actual network).
Three new Django integration tests authored against existing ingress/model
contracts, not executed here: scratch lacks Django, application checkout
and test PostgreSQL/Redis. Owner local acceptance pending; no claim of
live monitoring, provider telemetry, delivery, service availability or
production reliability certification.

## Separate staging/release evidence (not executed)

In isolated, owner-authorized release-like infrastructure, verify exact
release artifact and settings without production traffic or customer data:
- Establish externally hosted collector, isolated secret/spool per source,
  TLS/perimeter constraints, time synchronization, supervised timer, and
  independent relay/dead-man service per IW11 canonical runbook.
- Induce controlled application, broker and database faults separately.
  Verify independent failure signal and actual alert receipt, collect
  timestamps for fault, detection, receipt and recovery. Distinguish
  successful sampling from healthy service. Verify alert retries, backlog
  bound, overflow accounting, authenticated replay/deduplication and
  complete spool drain after recovery.
- Stop only the staging collector and verify actual missed-heartbeat alert
  from the independent service; verify recovery after restart. Record
  actual delivery and detection durations without assuming an SLA.
- Verify synthetic CDN object digest, host/FS/interface measurements,
  provider pool denominator, Redis finite memory limit, worker/queue and
  email/automation evidence where configured. Treat unsupported,
  stale/unavailable/unknown values distinctly. No simulated success in
  production metrics.
- Demonstrate governed incident permissions and evidence-based closure,
  scoped historical retention, safe sink output and credential rotation
  without loss of pending evidence. Keep failures and gaps with owners.
  Never expose provider keys, request bodies, raw logs or customer data.

Independent real network/failure-domain verification, provider adapter and
external alert/dead-man proof remain open for staging/IW18. System cannot
be certified production-ready using unit or test-client evidence alone.
Final CI remains frozen until explicitly authorized. Next: review owner
local acceptance before advancing to Batch F.

## E.4.1 — Transport exception isolation correction (2026-12-18)

Owner's first focused Windows run reported 18 tests in 4.378s, 17 passing
and one error in `test_lost_ack_replay_and_incident_recovery_without_internal_worker`.
Local SHA not explicitly supplied; remote feature HEAD verified
`2a6afb946530fb650070d2ddb4ef8ee53ad7392c` during correction.
The intentional lost acknowledgement raised OSError after successful
ingestion, exposing a pre-existing name collision: the collector's
`http()` helper shadows the imported `http` package, so all four
transport exception handlers referencing `http.client.HTTPException`
could themselves fail. Under mocking this manifested as a TypeError.

Import the concrete exception class directly and use it in all four
handlers (public probe, signed delivery, alert relay, dead-man heartbeat).
Do not change the helper interface, exception policy, evidence identity,
signature bytes, incident assertions, admission, or exit status. Four new
stdlib test methods exercise actual raised transport exceptions, including
socket/DNS/protocol failures, retained spool and exact replay, notification
retry and independently failed heartbeat. Before the fix these regressions
reproduced six errors (including parameterized probe cases); after the fix
all 14 collector/logging tests passed (0.038s), compilation passed.
Existing Django lost-ack regression remains unchanged. Owner must rerun
the focused group (22 tests expected) and existing IW11 regression group
from corrected HEAD. No Django runtime test execution in scratch, no
remote CI, production changes or merge. Batch E approval remains pending.

## Owner local acceptance evidence (2026-12-18)

Owner reported both requested corrected local validation groups passing:

| Test group | Passed | Runtime |
| --- | ---: | ---: |
| Batch E focused (collector, log safety, signed ingress and observability) | 22/22 | 3.931s |
| Existing IW11 monitoring/incident/reliability regression | 63/63 | 55.268s |

85 passing test executions, with successful test database teardown and no
reported errors. These are owner-reported summaries, not independently
executed here; exact local SHA, raw logs and database version were not
supplied. Remote feature HEAD verified
`d289c7ed6de95abeeeee8846d12dd548a6371eb1` at review. Corrected focused
run confirms the previously failing lost-acknowledgement regression no
longer errors; existing monitoring regressions passed. Local Batch E
acceptance evidence is complete; recommend owner approval before F.
Actual live external delivery/dead-man, separate host/failure-domain
verification, provider telemetry, staging recovery/capacity and exact
candidate final CI remain open. Do not repeat E suites absent relevant
changes. No CI dispatch, merge, or production activation.

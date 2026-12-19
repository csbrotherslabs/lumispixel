# IW17 Batch F — Enterprise hardening and remediation

2026-12-18. Owner approved Batch E (85 passing owner-local executions) and
F on the same `feature/iw17-enterprise-security-performance-validation` branch.
Verified entry SHA `6aed68f1dd7a1bcfe750e889d1ab5924a78f525a`, dev
`597c5a004863c7c5b145f2a07c244c3d92b4cec7`; no open IW17 PR.
Consolidated scope below. Discretionary CI frozen, no merge, production
activation, real provider traffic, queue processing or schema changes authorized.

## F.1–F.10 consolidated scope and current disposition

| Item | Work and disposition |
| --- | --- |
| F.1 Evidence reconciliation | Read approved A–E records; distinguish test-code completion, owner-reported acceptance and actual staging/provider evidence. Verified branch/PR. |
| F.2 Security remediation review | A corrected a confirmed privileged-account entry gap; E fixed the collector exception collision. No new authorization changes without evidence. Preserve all capability, fresh actor, tenant, CSRF, report ownership, financial and signed-media gates. Dependency/advisory and live edge validation remain open. |
| F.3 Performance attribution | Implement opt-in paired phase measurement for the exact prior smoke ramp; isolate TCP, HTTP headers/body, application wall/thread CPU, SQL execution, actual DB connect, query count and bytes; sample coarse database wait categories. Local measurement required. |
| F.4 Command Center bottleneck | Retain 400ms budget and required access audit. Review source and actual measured phases; do not remove audit, narrow metric visibility or cache authorization. Runtime correction conditional on evidence. |
| F.5 Reporting bottleneck | Retain 500ms budget, current report/source authorization and privacy/lineage. Source shows deliberately repeated fresh authorization at preview boundaries; do not collapse those checks speculatively. Runtime correction conditional on evidence. |
| F.6 Scalability/connection hardening | Actual wait-category sampling plus existing free-slot guard, exact sample coverage, bounded spool/queue/connection evidence. No speculative index/pool/concurrency or DB configuration changes. |
| F.7 Recovery/observability remediation review | D synthetic dump/restore and E signed ingress/lost-ack regression reviewed. Test-only timing exposes no SQL, payloads, session IDs or credentials; guarded loopback only. Independent actual recovery, alert/dead-man and provider evidence remain staging obligations. |
| F.8 Regression and evidence disposition | Add fixed-format timing protocol, paired sample tail summary, explicit capacity disposition distinguishing failure/breach/incomplete/within-observed-budgets. No weakened thresholds, checks or skips. |
| F.9 Dependency/configuration/release risk review | Existing A dependency review protocol retained. Owner to supply pip check and actual advisory evidence, or documented blocker. No auto-upgrades or fabricated clean scan. |
| F.10 Acceptance/handover | Persistent risk ledger, focused tests, exact candidate evidence and decision below. Remediation remains open until F.3 evidence identifies whether runtime or harness correction is warranted; G not authorized here. |

## Evidence carried from C

The original numeric IPv4 corrected workload reached 12 users with all 504
attempts attaining expected outcomes, 13 sampled cluster clients, minimum
84 free ordinary slots, TCP connect p95 43.60ms. Command Center 24 samples
p95 1731.68ms (400ms budget); Reporting 24 samples p95 1187.85ms (500ms).
Process CPU 24.797s / 23.392s elapsed, but combined load generator/WSGI/DB
client contention is not measured host CPU utilization. Two-user qualification
and 120-second short endurance both met all six sample-sufficient budgets.
Serial Batch B 1000-row p95 68.03/105.55ms for Command/Reporting is context,
not comparable end-to-end HTTP. No evidence for changing indexes, dropping
audit or authorization queries, enabling shared caching or increasing
connection limits. Rendering, database connection negotiation, execute/fetch,
lock waits, WSGI scheduling and CPU contention have not been separated.

## Attribution architecture

`IW17_CAPACITY_PROFILE=attribution` repeats the unchanged smoke stages,
roles, weights, 1000 workspaces, transport, budgets and stop/recovery logic.
It installs an outermost test-only middleware **only** within the explicit
LiveServer test settings; instrumentation active only with the opt-in profile
and dedicated test settings + disposable loopback DB + numeric loopback client.
No production middleware or settings change. The response timing header is
fixed numeric data on isolated test responses only. Reject missing/malformed
header; require one paired timing observation per successful expected HTTP
outcome (including intended 403), no service admission timing in the HTTP
attribution rows. Report body size, not contents.

- Application wall includes the downstream middleware/view/template path
  until response object returned. Thread CPU is not process or host utilization
  and clock granularity can vary. SQL execute wall excludes fetch and
  processing outside execute; actual DB connect wall includes initialization.
  Connect and SQL timings may overlap, so **never add their percentiles or
  subtract them to infer a residual**. Client total spans TCP through complete
  bounded body read, measured separately from unchanged overall operation
  wall in the workload driver. Header wait after connect and body-read timing
  are not pure network or queue delay; server and client share a host.
- Record per-scenario phase p50/p95/max and medians for the slowest 5% of
  **same-request** client total samples (tail count included). Do not compare
  arbitrary independent quantiles as if from identical requests. No p95
  certification below the inherited minimum 20 eligible samples.
- Sample active DB wait type at existing monitor cadence from the isolated
  test DB, excluding the monitoring connection. Only coarse allowlisted
  Lock/LWLock/IO/Client/other/no-reported-wait category counts, no PIDs,
  wait details or query text. Counts across snapshots are not duration,
  host CPU, DB CPU, and may miss transient waits. Test harness overhead
  differs from baseline; compare direction and attributable phases, not
  small before/after differences as proven optimization.
- Emit overall `IW17_CAPACITY_DISPOSITION`: failed, budget_breach,
  incomplete, or within_observed_budgets. A diagnostic breach retains
  evidence and stops escalation; OK test summary alone is not qualification.
  Insufficient samples, skipped stages, and unmet duration are never
  passing capacity claims. Existing stage results and assertions preserved.

## Risk disposition (no waivers)

| Risk | Evidence / decision owner |
| --- | --- |
| 12-user Command/Reporting thresholds | High, unresolved; F owner to run attribution, engineering to analyze phases and implement/verify evidence-supported correction or establish local harness limitation with documented staging follow-up. No capacity claim. |
| AI/email/employee tails and pagination one-offs (B) | Diagnostic; inspect attribution rows under the same load; no proven budget breach; no speculative tuning. |
| Installed dependencies/advisories and deployment configuration (A) | Open; owner isolated pip check + trusted advisory scan of actual installed environment; record affected versions/IDs if any. No remote production scan or auto-upgrade. |
| Auth/session, tenant/media, financial and governed actions | Owner-local scoped A acceptance, subsequent targeted D/E; exact-candidate CI and actual sandbox edge/media review open. |
| DB restore/media, provider PITR/RPO/RTO, worker failover/rollback (D) | Local synthetic restore proved; real backup/provider and staging drill open, no RTO extrapolation. |
| External alert/dead-man, host separation and provider telemetry (E) | Local qualified collector behavior; actual external provisioning/expiry/receipt/staging proof open. |
| Mandatory exact-candidate CI, existing branch rules and browser gates | G after explicit authorization; no bypass, no deploy; IW18 owns rollout decisions. |

## Owner-local evidence commands (Windows CMD)

Use current feature SHA and existing isolated `config.settings_test`
settings, local test PostgreSQL/Redis, no live providers.

```
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_attribution apps.internal_ops.test_iw17_attribution_integration apps.internal_ops.test_iw17_workload apps.internal_ops.test_iw17_performance_metrics --settings=config.settings_test --noinput
set IW17_CAPACITY_PROFILE=attribution
python manage.py test apps.internal_ops.iw17_capacity_acceptance --settings=config.settings_test --noinput > iw17-capacity-attribution.log 2>&1
set IW17_CAPACITY_PROFILE=
python -m pip check
```

Share sanitized attribution log, exact SHA, focused result and pip check.
Do not submit secrets or customer logs. For dependencies, follow the existing
Batch A advisory procedure: trusted scanner from a separate audit environment
against the exact installed target environment or sanitized resolved input,
record advisory IDs and scanner version/date; do not silently install or
change runtime requirements. Report tool unavailability as a blocker.
No need to repeat earlier suites unchanged. After attribution, execute
targeted source correction/regressions if warranted; preserve original B
serial and C smoke budget comparisons and final G requirements.

## Actual implementation checks

Five benchmark/test modules implemented/modified. Python compilation and
22/22 scratch stdlib tests passed (0.004s: new attribution tests plus existing
B/C helpers). Three new Django middleware tests authored, not executed in
scratch (no Django/full application/PostgreSQL test runtime). Explicit
attribution profile not executed, no independent DB/host evidence and no
claim of lower latency. This is the first consolidated F implementation
checkpoint, **not Batch F acceptance**. Runtime optimization deliberately
deferred until measured evidence. No CI/PR, merge or production changes.

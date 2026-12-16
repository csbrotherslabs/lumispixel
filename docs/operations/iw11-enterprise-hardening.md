# IW11.16–17 — Enterprise security, performance and scalability

## Security boundary

- Ingress remains write-only, HTTPS, HMAC authenticated, exact UTF-8 JSON/schema, environment- and source-scoped, bounded to 8 KiB, no externally supplied probe targets. Three fixed source quota rows maximum through the HTTP path. A per-source transaction lock permits 30 new events per UTC minute; identical replay is idempotent and altered replay conflicts. 429 backpressure and generic 503 for database failures preserve collector retry. Invalid signatures do not touch the quota. This does not eliminate pre-authentication network DoS; enforce approved source IPs, size/rate/connection limits at the edge before enabling the endpoint. Independent endpoint provisioning and signing key rotation rehearsal remain deployment work.
- All observation publishers acquire the same per-dependency policy lock before changing the latest pointer; multi-dependency publication uses stable key ordering. Incident transitions and reconciliation use the same lock. Resolution and closure require the currently projected observation to have been evaluated by the current policy and satisfy fresh consecutive recovery evidence. Equal/older source samples cannot count twice. If a publication's policy evaluation fails, recovery remains blocked until reconciliation or newer evidence.
- Employee mutations re-read current eligibility and capabilities after obtaining the incident/maintenance lock. Record scope is additionally limited to known governed dependencies. Existing scoped support alert permissions and audit metadata contracts are preserved. No new remote execution, provider mutation, or frontend dependency.
- These are application-level controls, not a formal penetration test. Revocation is checked at action time; an already executing authorized transaction is not retroactively cancelled.
- Notification processing is bounded to 100 candidates per dispatch and 500 employee candidates per incident notice. Over-budget recipient sets fail visibly rather than silently deliver a partial fanout. Review routing before reaching that size. Soft task limits propagate.

## Performance

Migration 0031 adds ExternalEvidenceQuota and targeted indexes for pending monitoring runs, active alert ordering, severity-filtered incident lists, recurrence lookups, incident event periods and response cycles, and source observation time. Test migration/restore on PostgreSQL. New indexes add write/storage costs; production index-build duration must be reviewed for a large existing database before rollout.

Historical capture scans the bounded source-time range, not entire history. It preserves worst-outcome minute-bin semantics, caps inputs at 100,000 and incident events at 10,000, and reads completed hourly rollups once, batch-upserting changed daily rows. Latest reconciliation selects mismatched projections instead of checking every policy individually. Active alert counts exclude resolved rows before aggregation and the overview remains bounded to five recent unresolved alerts.

Transaction-local PostgreSQL statement/lock budgets: ingress 3s/1.5s, internal publication and employee incident operations 5s/2s, rollups 10s/2s. Restore prior settings after success; roll back on errors. These are per-statement budgets, not total job deadlines; Celery hard/soft limits remain independently enforced.

## Consolidated acceptance

The existing PostgreSQL foundation suite includes test_iw11_hardening (authenticated quota, replay/rollback, HTTP 429/503 sanitization, concurrent admission, revoked employee, unevaluated recovery, pooled timeout restoration, method restrictions). A separate explicit iw11_scale_acceptance test seeds >=1,000,000 raw observations, 10,000 historical incidents and 10,000 synthetic alerts using the test database guard. It measures ten warmed samples per page, p50/p95 and maximum queries, and verifies a bounded rollup capture. Synthetic fixtures are never production data. The p95 targets are overview 300ms, infrastructure/workers/evidence 400ms, incident list 500ms, detail 300ms, history 750ms; overview <=12 queries, detail <=20, other tested pages <=20. Rollup capture <15s. These are CI test targets, not measured or production guarantees. Page timing includes Django test-client rendering, not browser/network latency. Evidence log iw11-scale.log is retained with existing foundation artifacts. No new local multi-hour testing loop required. Browser acceptance remains the existing consolidated Batch F suite.

## Release prerequisites

No production changes or external provisioning. Required CI, actual scale measurements, visual acceptance and end-to-end independent failure/recovery/notification rehearsal must be verified in IW11.18. Review initial capacity thresholds, ingress/recipient limits, provider telemetry availability, approved retention and migration deployment plan.

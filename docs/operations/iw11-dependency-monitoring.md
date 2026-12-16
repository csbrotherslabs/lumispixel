# IW11 Batch B — Dependency monitoring

## Scope and rollout

Apply migration 0027 after 0026. Periodic checks remain opt-in. Set IW11_APPLICATION_PROBE_PORT to an approved loopback HTTP listener port (0 disables it); no arbitrary URLs, redirects or request-supplied probe targets. The local liveness endpoint demonstrates HTTP reachability of that listener, not external availability, Gunicorn inventory or Nginx health. On production loopback, the probe sends the existing trusted proxy scheme header; verify the intended local listener and host before enabling. The public readiness contract is database + Redis only, consistent with existing deployment documentation; B2 is monitored separately. Public endpoint responses remain generic.

PostgreSQL activity uses one bounded pg_stat_activity query; current-database session count and cluster max_connections are separate metrics, never a calculated utilization percentage. Long transactions are a lower-bound count of visible transactions; no SQL text or user details are collected. Connection pool saturation and HTTP error trends require further telemetry.

Enable IW11_QUEUE_OBSERVATION_ENABLED only after verifying standard Kombu Redis list layout and broker ACLs. Four priority lists per configured queue, a single nontransactional LLEN pipeline; never scans keys, reads message bodies, or changes broker state. Excludes active, reserved, unacknowledged and ETA tasks. Oldest ready message age is unavailable until reliable enqueue timestamps are instrumented. No queue threshold is invented. Worker response evidence is read from the existing IW10 singleton; enable IW10_WORKER_OBSERVATION_ENABLED independently. Source timestamps are preserved and silence is unavailable rather than zero workers.

Dispatcher task heartbeat is durable and means the task reached its worker; not an independent Beat process heartbeat. Manual CLI calls do not refresh it. A missing/stale heartbeat can be seen without polling the broker, but independent alerting is Batch C. Up to five terminal monitoring outcomes finished in the last 15 minutes are sampled, with the latest finish timestamp retained; not a failure rate. Collection exceptions produce sanitized unavailable evidence and a partial run; planned provider gaps do not count as execution failures.

Email reconciliation reuses the existing cache heartbeat (may be unavailable with per-process cache). Recent email outbox and IW10 AI attempt samples are limited to 100 records from the last 15 minutes, with no customer details. Email sent means transport accepted, not verified delivery; AI attempts are not provider endpoint checks. No activity is unavailable, not healthy. B2 bucket metadata remains a bounded direct check; Cloudflare media delivery requires an approved synthetic object or provider integration, not an arbitrary customer photo. No actual provider or host configuration is assumed.

Observed evidence is a distinct status for measurements that cannot establish health. Metric keys and values are allowlisted; source time is distinct from collection time, and stale values are withheld from current presentation. Legacy alerts only follow the original three direct probes; expanded alert thresholds, incidents and notifications belong to Batch D. All new telemetry is read by dashboard from persisted evidence, never request-time probes.

## Acceptance

    python manage.py test apps.internal_ops.tests_system_monitoring apps.internal_ops.test_iw11_monitoring_foundation apps.internal_ops.test_iw11_dependency_monitoring config.test_deployment_health --verbosity 2

CI runs the consolidated foundation and dependency tests with PostgreSQL, plus migration drift and regression. Live provider integration, public availability, host/pool metrics, true oldest queue age, provider delivery telemetry and process-level health remain explicit gaps; no production configuration changes in this batch.

# IW11 Batch C — Independent monitoring and infrastructure capacity

## Deployment boundary

No external service is provisioned by this change. Run scripts/iw11_independent_monitor.py on a separately hosted Linux system for public availability and on the application host for host capacity. Python standard library only; no Django, Redis, PostgreSQL, or Celery dependency on the collector. Use one process per source/environment and a dedicated unprivileged OS user. Run once per minute using a supervised timer with a bounded service timeout (e.g. 55 seconds); never install an external availability monitor on the same failure domain as LumisPixel. Configure independent alert delivery and an independent dead-man service that notifies on missing heartbeats; the collector alone cannot alert if its own host is down.

Apply migrations 0026–0028 before enabling ingestion. Schedule retention via IW11_MONITORING_ENABLED or run the bounded prune_system_monitoring command periodically even if only external evidence is enabled. Set distinct random signing keys (at least 32 bytes, never Django SECRET_KEY) in application settings IW11_EXTERNAL_AVAILABILITY_SECRET, IW11_EXTERNAL_HOST_SECRET, IW11_EXTERNAL_PROVIDER_SECRET as needed. Empty disables the source. Use separate credentials and spool directories per environment. Restrict ingress request size (8 KiB) and rate at Nginx/Cloudflare before exposure; permit only approved collector egress IPs where feasible. The application endpoint enforces HTTPS, HMAC, timestamp, body size, exact schema, source allowlist, environment, and idempotency. It is write-only and does not expose diagnostics. No session or CSRF token grants access. Signing credentials are not stored in observations.

Collector environment (per source):
- IW11_ENVIRONMENT: dev or prod, matching configured gallery environment.
- IW11_PUBLIC_ORIGIN: approved HTTPS application origin, no path/query.
- IW11_SIGNING_SECRET: corresponding source secret.
- IW11_INDEPENDENT_ALERT_WEBHOOK: independent HTTPS endpoint accepting JSON signal transitions (adapt via an approved relay if needed).
- IW11_INDEPENDENT_HEARTBEAT_URL: independent HTTPS endpoint accepting POST JSON heartbeat (configure missed-heartbeat alert externally).
- IW11_SPOOL_DIRECTORY: private writable directory, local to collector.
- IW11_NETWORK_INTERFACE: approved Linux network interface, not loopback.
- IW11_FILESYSTEM_PATH: approved filesystem, defaults to /.
- Optional availability collector IW11_CDN_PROBE_URL and IW11_CDN_PROBE_SHA256: small public, noncustomer synthetic object (max 64 KiB), expected lowercase SHA-256. Set IW11_EXTERNAL_CDN_ENABLED on the server only after configuring both.

Run:
    python scripts/iw11_independent_monitor.py --source availability
    python scripts/iw11_independent_monitor.py --source host

Availability checks use HTTPS certificate verification, no redirects and bounded reads. No direct public database/Redis probe or exposed credentials. Readiness 503 indicates a critical dependency problem without identifying which. CDN response hash checks the specific synthetic path only. The collector keeps a bounded SQLite spool (2000 pending events, max 24h), retries up to eight events per invocation, re-signs on replay while preserving source time, and reports evidence delivery/alert delivery/heartbeat failures separately. Expired or overflow events are dropped and counted, not silently marked healthy. Explicit permanent protocol rejections (400/409/413/415) are discarded and counted; transient and authentication errors remain pending. Inspect collector exit status and correct configuration. IW17 Batch E adds pending_count, spool_drained and oldest_pending_age_seconds (null when empty); evidence_delivery_ok only describes the attempted batch, not whether the spool is fully drained. Existing exit-status semantics are unchanged. See [IW17 Batch E](iw17-batch-e.md). External transition notifications are best-effort with retry on subsequent matching readings, not a durable notification outbox; Batch D provides governed incident notifications. A missing dead-man heartbeat requires an external service configured to alert independently. HTTPS destinations and webhook adapter compatibility require operator verification. Never print signing credentials or webhook URLs.

## Evidence contract

POST /api/monitoring/v1/evidence/ with application/json and headers X-IW11-Source, X-IW11-Timestamp (current Unix seconds), X-IW11-Signature (lowercase hex HMAC-SHA256 over source + newline + timestamp + newline + exact UTF-8 body). Body example for an authorized provider adapter:
    {"version":1,"environment":"dev","source":"provider","event_id":"<fresh UUIDv4>","observed_at":<Unix seconds>,"readings":[{"key":"platform.database_pool","status":"observed","latency_ms":null,"metrics":{"used_connections":12,"connection_limit":50},"reason":""}]}

These values are illustrative. Provider adapter must obtain actual pool utilization with matching denominator; no provider connection/API is implemented. A replay with identical bytes is idempotent, altered replay rejected, events older than 24h or in future rejected. Maintain NTP. Only one trusted source instance per environment per source type initially; multi-host topology requires later versioned identity design. Ingestion writes canonical HealthObservation and MonitoringRun records without the Celery execution lease. Latest state is row-locked and cannot regress due to delayed outage evidence. Internal collector never overwrites external evidence. Public API returns only generic status.

Host capacity is observation, not health: CPU busy basis points from Linux host counters (one-second delta, not container quota), total/available memory, total/used space for one filesystem, selected interface throughput (not link utilization), and read-only systemd Beat service state. No unrestricted shell or remote restarts. Database activity from Batch B remains separate; verified provider pool denominator required. Worker capacity beyond response counts, Gunicorn/Nginx process inventory and independent HTTP error rates remain unavailable until appropriate telemetry exists. Optional IW11_REDIS_CAPACITY_ENABLED permits one read-only INFO memory query against the existing broker; report used bytes and only a finite positive maxmemory limit when returned. Provider resource quotas may differ and are not inferred. No incident alert thresholds are invented. The existing alert and incident workflow is extended in Batch D.

## Acceptance

Run consolidated CI for IW11 foundation, dependency and external monitoring tests; verify migration drift and the readiness failure-isolation contract. Separately perform an approved deployment rehearsal on isolated infrastructure: stop application, broker, and database one at a time, verify independent alerts, spool buffering, recovery replay, and dead-man expiry. Test no live external destination from automated tests. External monitor provisioning, real host credentials, provider telemetry and live failure rehearsal remain release prerequisites, not completed claims.

Batch G adds a database-backed authenticated admission budget of 30 new events per source per UTC minute. Identical replays do not consume new-event quota; altered replays remain conflicts. Over-budget submissions return 429 with Retry-After: 60, database failures return generic 503, and the collector preserves pending evidence for retry. This is not a replacement for perimeter request-size, connection, IP and rate controls; these must be configured before exposure. No provider or edge changes were made.

# MP7.13.5.10 — Performance diagnostics and guardrails

## Server diagnostics

All settings default off. PUBLIC_PERFORMANCE_TIMING=1 adds Server-Timing: app;dur=<ms> on allowlisted public GET/HEAD non-streaming responses; this is inner Django pipeline duration, not network TTFB. PUBLIC_PERFORMANCE_LOGGING=1 independently emits one JSON event per matching request: event, fixed route label, status and duration. No paths, query strings, IPs, identities, request IDs, SQL or bodies in these events. The dedicated logger does not propagate to the request-ID formatter. Enable only with operator review of log capacity, retention and access. Suggested alert: sustained p95 app_ms above a measured route baseline with sufficient samples. No alerting backend is provisioned.

## Local browser diagnostics

With local DEBUG, set PUBLIC_PERFORMANCE_BROWSER_DEBUG=1 and restart Django. Open an allowlisted public page and run window.lumisPerformance.snapshot() in DevTools. No extra script requested by default; no persistent storage or telemetry. Snapshot includes navigation TTFB, app duration if supplied, latest observed LCP, CLS session-window snapshot, maximum observed interaction event duration, long task count and aggregate resource counts/transfer sizes. Unsupported metrics are null. Event duration is NOT official INP; long task count is NOT Lighthouse TBT. Snapshots are not field Core Web Vitals. Browser support, hidden-tab lifecycle and bounded timing buffers limit coverage; transferSize zero can mean cached or unavailable. No resource names or URLs are returned.

Production field measurement should use the official Web Vitals implementation or approved RUM service after privacy review, sampling, ingestion limits, retention and p75 aggregation. Do not treat debug snapshots as field INP or a production RUM deployment.

## Deterministic CI guardrails

config/public_performance_budgets.json defines provisional byte ceilings for explicit homepage source inventories (not compressed/network payload). Tests reject oversized inventories, unexpected homepage script references and broken diagnostics contracts. Existing browser network checks cover mobile vs desktop script requests and legacy dependencies; existing rendering tests enforce query budgets. Future resource additions must update inventory and justify budget impact; this is not a complete network inventory. No Node build or new runtime dependency.

## Lighthouse release gate

Export Lighthouse JSON from Chrome DevTools, ideally three cold runs per URL/profile with the same browser/Lighthouse version, server mode, URL, throttling and screen settings. Keep separate baseline and candidate folders. Use synthetic/non-sensitive URLs; reports may contain URLs and request metadata.

    python scripts/check_public_lighthouse.py --profile mobile --report candidate1.json candidate2.json candidate3.json --baseline baseline1.json baseline2.json baseline3.json

Repeat for desktop and representative public routes (homepage, products, pricing, get-started, login). Without --baseline the absolute budget applies. Median thresholds are provisional: score >= 0.90, LCP <= 2500 ms, TBT <= 200 ms, CLS <= 0.10, FCP <= 1800 ms. Baseline regressions above the greater of 15% or per-metric noise floor fail. Exit code 0 pass, 1 budget violation, 2 invalid/incomparable reports. Manually verify identical environment, extensions, cache state and target. No automatic Lighthouse run or pass claim. Field INP target <= 200 ms at p75 once approved RUM exists.

## Deferred validation

Run python manage.py test apps.core.test_public_performance_guardrails apps.core.test_public_rendering_performance config.test_static_deployment --verbosity 2, the opt-in browser suite, full regression and final Lighthouse gate. Inspect headers/logs with synthetic data, confirm production debug script is absent, private routes are not timed and static responses are unchanged. Record measured budgets and adjust only with evidence and review.

## MP7.13.5.11.2B — Authenticated latency breakdown

Set PUBLIC_PERFORMANCE_TIMING=1, PUBLIC_PERFORMANCE_LOGGING=1 and PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=1 in local .env and restart Django. The detailed option requires at least one of timing/logging and is off by default. Under DEBUG, inspect the document response Server-Timing header in DevTools Network; the structured console log includes db_queries, db_ms, authenticated (boolean or null), and fixed phases authentication, pricing, workspace_navigation, internal_navigation, notifications when exercised. Each phase reports elapsed ms, executed query count and query execution ms. Only the default DB connection is measured; execute timings exclude opening a connection, cursor acquisition, ORM materialization and template work. App time minus query time is not pure CPU time; it includes connection setup and other overhead. No SQL text, parameters, identifiers, URLs, cookies, credentials or query strings are logged. Detailed headers are DEBUG-only; logs are opt-in. Do not enable detailed logging in production without retention/access/capacity review.

Compare signed-out and synthetic signed-in users (client, owner, studio member) on /, /products/, /pricing/. Take at least three cold requests and three repeat requests per route/auth state; record median app and DB timing, query count, and browser TTFB separately. Keep pricing live and verify notification changes, invitation expiry and membership revocation on the next request. Compare local database versus remote only with a separate approved environment; do not change DB_CONN_MAX_AGE, pooling or credentials as part of this phase. A high residual may indicate connection setup or other application work; investigate rather than interpreting it as database execution time. No measured latency improvement claimed until the rerun.

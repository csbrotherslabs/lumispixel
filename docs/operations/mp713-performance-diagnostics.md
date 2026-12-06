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

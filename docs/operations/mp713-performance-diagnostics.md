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

## MP7.13.5.11.3B — Live public catalog and rendering breakdown

The December 5 local mobile audits reported document server response times of approximately 1372 ms (home), 1255 ms (pricing), 22 ms (products), and 31 ms (get-started). The two slow routes are the ones that read the public billing catalog. This is correlation, not a measured phase breakdown; database transport, connection setup, execution, and template processing remain possible contributors.

Home and pricing now read the public catalog in one SQL statement using ORM UNION ALL with a JSON object per row (plan, USD price, allowance, entitlement). The result is grouped and ordered in Python; there is no join multiplication, shared cache, TTL, schema change or persistent connection setting change. The legacy catalog retains its three-query path. Public filters, exact prices, annual arithmetic, configured entitlements, missing-data semantics and live launch availability remain unchanged. Run the parity tests on both SQLite and PostgreSQL before acceptance.

With the existing opt-in timing, logging and DB diagnostics enabled, new fixed phases are page_render (home/pricing view including context processing), pricing_read (query construction, connection acquisition, execution and result grouping), and pricing_format (display formatting). The existing pricing phase also includes comparison-row assembly. These phases are nested, not additive. db_ms is execution-wrapper time and does not independently measure connection setup; pricing_read minus db_ms includes ORM and grouping overhead as well as possible connection acquisition. Do not infer a network-only duration. No SQL strings, values or provider identifiers appear in diagnostics.

Compare matched signed-out and synthetic signed-in requests across the same database and server settings. Record three or more runs per state, medians of app, page_render, pricing, pricing_read, pricing_format, db_ms, db_queries and document TTFB. If high residual persists, isolate connection acquisition using approved local DB/connection instrumentation before considering changes to pooling. Do not change credentials or global DB connection settings for this story. Target one billing statement and no additional queries on anonymous public catalog pages; actual latency improvement is unverified until measured.

## MP7.13.5.11.3F — Regression correction: catalog correctness first

The local validation run reported 49 tests, 16 failures and one error; the submitted tail shows the public pricing catalog falling back to unavailable on both homepage and pricing, and the native-width hero fixture producing no srcset. The underlying database exception traceback and earlier failing tests were not included. Restore the previous bounded four-query public catalog prefetch path (one query when no public active plans exist); remove the unvalidated UNION ALL/JSON optimization. Retain the pricing_read, pricing_format, page_render and DB timing diagnostics, live uncached values, and no-catalog route guards. Log database exception class only; never log SQL or exception details via this warning. This supersedes the earlier one-statement acceptance target. The catalog must render accurately before any performance audit; assess measured latency before attempting another optimization. Preserve the five-percent derivative savings rule; make the native-width test use deterministic high-entropy lossless pixels so that the fixture is compressible by lossy WebP relative to its original. Original/fallback assertions remain. Fix the multiline Django template comment that was emitted into HTML. Rerun the complete targeted suite and inspect remaining failures before Lighthouse. No local database execution or release approval claimed.

## MP7.13.5.11.4A — Connection and catalog latency profiling

The next single-run mobile audits still put document response near 1352 ms for home and 1205 ms for pricing, versus about 18 ms for products and get-started. Do not treat this as proof of a slow query or of remote database latency. The previously passing four-query ORM prefetch path is retained; projections now select only fields used by public display, including the required child plan IDs for ORM attachment. Provider IDs, entitlement metadata, timestamps and unrelated fields are not fetched. No new caching, UNION, raw SQL, schema/index, database credentials or pooling changes. Populated comparison remains four statements, legacy three, empty catalog one. Existing live pricing, missing values, USD filtering and availability tests remain the correctness gate.

Run locally in the activated environment against the intended development database, outside transactions:

    python manage.py test apps.core.tests_pricing_sync apps.core.test_public_catalog_profiler apps.core.test_public_rendering_performance apps.core.test_public_performance_guardrails --verbosity 2
    python manage.py profile_public_catalog --samples 5 > catalog_profile.json

The DEBUG-only profiler performs read-only paired samples: explicitly close/reopen the Django default connection, time ensure_connection, execute the real comparison catalog, then repeat without closing. It reports individual samples and medians, backend vendor, four fixed query-order durations, pricing_read and pricing_format and plan count. No SQL, connection URL, host, credentials, price values or visitor data. Cold means a newly opened Django connection, not flushed database/OS caches or necessarily a new upstream pooler connection. Warm ensure_connection does not independently time health checks, which may occur later during cursor acquisition. Query timings include driver/network execution, not pure server CPU, and omit some fetch/materialization overhead. The command does not alter connection lifetime settings; its own connection is closed at exit. DEBUG is not proof the configured database is local; verify it is the intended development database before use.

For request-level comparison, stop the local server, enable PUBLIC_PERFORMANCE_TIMING=1, PUBLIC_PERFORMANCE_LOGGING=1, PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=1, restart and collect three signed-out GET document requests per route. On Windows cmd use set KEY=1 for each variable before runserver. In a second cmd window, curl.exe -s -o NUL -D - http://127.0.0.1:8000/ and repeat for /pricing/, /products/, /get-started/. Share only Server-Timing headers and sanitized structured timing events; do not share cookies or credentials. Compare app time with pricing_read, pricing_format, query count and total query execution time. Direct profiler timings exclude HTTP/template rendering and cannot be substituted for browser TTFB. If connection setup dominates, evaluate connection reuse separately under matched configuration and concurrency; if SQL round trips dominate, investigate a separately tested alternative; if template/other work dominates, profile that phase. No change to deployment settings until evidence and explicit approval. Turn diagnostics off when done.

### 4A follow-up: development database profiler error

The user reported all 43 targeted tests passed, but the real development database profiler returned a generic ProgrammingError. The cause is not yet established; the test database and configured development database can differ. The profiler now reports connection close/open, expected statement order (plans/prices/allowances/entitlements), or catalog work outside execute, cold/warm state, backend and a validated driver SQLSTATE when available. Only fixed hints and the exception class are included; raw driver messages and SQL are not printed. Check the development database selection and billing migration status with `python manage.py showmigrations billing` (read-only). Do not automatically apply migrations, alter database settings, disable pooling or change queries based solely on the exception class. Rerun the profiler without output redirection to capture the sanitized error. The new error-path tests are pending local execution; latency acceptance remains pending.

## MP7.13.5.11.5A — Full HTTP request lifecycle

The December 6 01:03–01:04 local mobile reports show HTTP 200 for all four documents and document response times 1392 ms home, 12 ms products, 1348 ms pricing, 19 ms get-started. Observed LCP breakdown TTFB is 1396.325, 14.640, 1349.560, 21.060 ms respectively. Home's latest LCP node is the initial hero image (not the preceding run's text candidate). Its observed resource load delay/duration are 23.966/13.857 ms. These observed trace phases do not add up to simulated LCP. Home and pricing continue to have slower document responses even after applying the six billing migrations. The catalog profiler's median cold/warm total 43.418/3.464 ms cannot explain this by itself; measurements were from a separate process.

Retain the four-query projection and existing diagnostic middleware. Do not introduce caching, change connection settings, move authentication, or optimize SQL without request-level evidence. The new standard-library scripts/profile_public_http.py measures actual GET requests to the fixed IPv4 loopback server (default port 8000), interleaving five samples per route, including the first request. New TCP connection per sample; no cookies, credentials, redirects, browser assets, external hosts, or proxy. Require HTTP 200 HTML and detailed diagnostic Server-Timing. Home/pricing must contain all four launch catalog plan markers and the expected phase timings. Output only fixed paths, numeric status, document size, timings and medians; no response HTML, SQL, headers, identifiers or cookies. A catalog marker is not proof of exact pricing correctness; the existing pricing tests cover that separately.

In activated Windows cmd, after pulling the branch:

    python manage.py test apps.core.test_public_http_profiler
    set PUBLIC_PERFORMANCE_TIMING=1
    set PUBLIC_PERFORMANCE_LOGGING=1
    set PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=1
    python manage.py runserver

From a second cmd window in the repository, with the intended local DEBUG server running:

    python scripts/profile_public_http.py --samples 5 > http_profile.json

Share http_profile.json. If command errors, rerun without redirection and share the sanitized error. No full browser rerun required merely for adding this standalone profiler. Stop server and clear the flags (set each variable to 0) after capture. Do not use on production. The server remains unchanged; the command does not open the application database directly.

Interpretation: connect_ms measures local TCP connect; headers_ms measures start through complete HTTP response headers (TTFB proxy, not exact first-byte time); body_ms is remaining body read time; total_ms includes both. app_ms covers the existing middleware's measured interval, not the outer middleware, WSGI transport or queueing. outside_app_ms is headers_ms minus app_ms (can be slightly negative due to rounding/measurement differences). render_excluding_pricing_ms is page_render minus pricing for the catalog routes, not pure template time; other context processors and tags are included. Nested phases are not additive. db_ms excludes some cursor/connection setup and fetch/materialization costs. Compare per-sample and median times; do not subtract unrelated medians to infer an exact phase. Interleaving does not establish cold database state. If pricing_read dominates, isolate connection acquisition and ORM/driver work in the request; if render residual dominates, profile template loading, rendering and tags; if outside-app dominates, investigate WSGI/server/host overhead and browser-only differences. A small HTTP result despite slow Chrome document timing calls for matched browser reproduction, not speculative source changes. No performance gain or release acceptance is claimed.

## MP7.13.5.11.5A.1 — Database connection and query latency isolation

The successful five-sample signed-out HTTP profile (20 HTTP 200 responses) measured median app/pricing-read/SQL execution times of 1112.47/1075.01/358.83 ms on home and 796.89/790.77/250.51 ms on pricing. Each had four queries. Products and get-started had zero queries and median app time 7.82/7.95 ms. Median per-request pricing-read minus SQL execution was 716.18 ms (home) and 553.65 ms (pricing). This is unclassified retrieval work, not proven network or connection overhead. The earlier separate-process cold/warm catalog profile was much faster; database configuration, transport and runtime state must not be assumed identical. Cache or pooling changes are not yet justified without the breakdown.

When the existing timing/logging and detailed DB diagnostics are enabled in DEBUG for home/pricing, observe the synchronous catalog read using the current thread's default Django connection wrapper. Temporarily wrap connect, cursor and close_if_health_check_failed on that instance only, and use execute_wrapper for statement execution. Restore the prior instance attributes and wrapper in finally, including errors. No early connection acquisition, forced connection close, additional query, altered transaction, cache, configuration or SQL. No diagnostics on other routes or production (DEBUG=False) beyond existing instrumentation. Direct catalog management-command measurements remain unchanged.

New fixed timing metrics (milliseconds):
- pricing_connect: exclusive Django connect span, including driver establishment and connection initialization not attributed to a nested span. Not pure TCP/TLS time.
- pricing_health: exclusive health-check method span (may be a no-op).
- pricing_cursor: exclusive cursor acquisition, excluding nested measured work.
- pricing_sql: exclusive execution-wrapper duration within the catalog, with ordinal pricing_q1 through pricing_q4 and pricing_q_other for any additional statements. Normally the order is plans, prices, allowances, entitlements, but the labels are ordinal rather than SQL inspection. Raw connection initialization/health-check SQL may not pass through execute_wrapper.
- pricing_read_other: remaining profiled read time (ORM construction, row fetching/materialization, attachment, instrumentation, and any work outside measured spans); not a pure ORM CPU timer.

These five exclusive categories partition the instrumented block, up to rounding and outer phase overhead. Do not add ordinal query times a second time. Count metrics are method calls/statement wrapper invocations, not proof of successful physical connections or health-check round trips. Zero connect calls indicates no observed Django connect call, not proof of a warm upstream database. Existing db_ms includes the outer wrapper overhead and can differ slightly from pricing_sql. No SQL text, values, connection URL, host, credentials or session data are emitted.

Run locally after verifying the intended development database:

    git pull origin feat/premium-homepage
    python manage.py test apps.core.test_public_http_profiler apps.core.test_public_performance_guardrails apps.core.tests_pricing_sync apps.core.test_public_catalog_profiler --verbosity 2

Stop the prior server, use the previously working port 8765 and start with the existing flags:

    set "PUBLIC_PERFORMANCE_TIMING=1"
    set "PUBLIC_PERFORMANCE_LOGGING=1"
    set "PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=1"
    python manage.py runserver 127.0.0.1:8765 --noreload

From a second command prompt:

    python scripts/profile_public_http.py --port 8765 --samples 5 --db-detail > http_db_profile.json

The new --db-detail option requires every fixed metric on the two catalog routes and produces schema version 2. Old reports and ordinary profiler mode remain supported. All four HTTP routes retain the existing 200/document/catalog checks. Share the JSON or the sanitized error. Afterward stop the diagnostic server and set the flags to 0. The unit/integration tests cover strict parsing, no-op/production guards, restoration after exceptions, and actual route/query metrics. Local execution and production-equivalent performance remain pending. If connection dominates, compare a matched development-only connection reuse experiment under an appropriate server worker model; if query execution dominates, investigate individual statements/round trips; if residual dominates, isolate result fetching/ORM work. Do not globally enable persistent connections in Django's threaded development server as a production recommendation.

## MP7.13.5.11.5A.2 — Database connection reuse and pooling evaluation

5A.1 measured one Django connect call in each of ten signed-out catalog requests. Median exclusive connection time was 507.56 ms home and 449.92 ms pricing; catalog SQL time 251.26 and 262.70 ms. Each route executed four statements with comparable ordinal medians (~58–67 ms). Connection/driver work and query round trips dominate; individual server-side SQL time was not measured. The 43 targeted regression tests passed after isolating basic timing tests from environment flags.

Current config/settings.py already defaults to CONN_MAX_AGE=0 in DEBUG and 60 otherwise for URL-configured databases; CONN_HEALTH_CHECKS=True. DB_TRANSACTION_POOLING selects an explicitly configured DB_POOL_URL, forces CONN_MAX_AGE=0, disables server-side cursors, and sets prepare_threshold=None. These are source defaults, not a verified inventory of deployed settings. The dependency list includes psycopg[binary], not an explicit psycopg pool extra. Do not add another pool or turn on transaction pooling automatically. A transaction pooler reuses upstream server connections, but the application's client connection still has establishment cost. Django native driver pooling is a separate option and requires a compatible dependency/configuration.

Run against the intended development PostgreSQL database, not a production DSN, after stopping the prior diagnostic server if desired (no server is required for this command):

    git pull origin feat/premium-homepage
    python manage.py test apps.core.test_public_connection_reuse apps.core.test_public_http_profiler --verbosity 2
    python manage.py profile_public_connection_reuse --samples 5 > connection_reuse_profile.json

The new command invokes the real Django WSGI handler sequentially on one thread, with anonymous GETs, and closes every response to trigger request_finished and Django connection lifecycle hooks. It warms one document per route before the measured scenarios, closes the database between scenarios, and compares max age 0 versus 60 seconds in the same process using the same configured direct database endpoint and unchanged health checks. It collects five requests per route per mode (40 total measured, plus four warmups), per-sample timings, first sample, subsequent medians, connection-retained-after-response indicator, counts of observed connect calls, and the existing exclusive DB spans. It preserves launch plan marker and query-count checks. Connection age is restored even on failure, and the command closes its own connection; no .env/settings/deployment changes, endpoint switching, schema, cache, or dependencies. Only fixed metrics and safe configuration booleans are exported. DEBUG alone does not establish that a database is a development database; verify before running.

WSGI headers time is local handler time, not network TTFB. No TCP server, browser, concurrent load or production-equivalent environment. The first request of the second catalog route can already reuse the connection from the first route. The experiment has sequential mode order (baseline first), so network drift or server cache effects can confound comparisons; use connection counts and subsequent medians, not an assumed warm state. A 60-second connection can expire during a long experiment; actual observed counts are decisive. A retained Django connection does not prove upstream pool state. Reused health checks may add a round trip. No global persistent-connection changes for the threaded Django development server.

An optional configured transaction-pool-only run is supported with --configured-pool when the process already has DB_TRANSACTION_POOLING enabled and the existing safeguards are present. It never chooses or provisions a new endpoint, and rejects native driver pooling for the direct comparison. Do not enable the pool without a verified development pool endpoint. Pool performance remains unmeasured if it is not available. Compare a pool report only when endpoint/database identity, data, region and environment are verified by the operator. Do not expose DSNs. A production decision additionally requires worker/thread counts, Celery connections and other clients, database limits and reserve capacity, idle timeouts, failover recovery and transaction-dependent features (server-side cursors, prepared statements, session state, advisory locks, LISTEN/NOTIFY). A single-worker read benchmark cannot establish concurrency, transaction safety or connection-budget adequacy. Current recommended default is retain existing production connection settings pending measured results; cache evaluation remains a separate decision. Reference: https://docs.djangoproject.com/en/6.1/ref/databases/ and https://docs.djangoproject.com/en/6.1/ref/settings/#conn-max-age.

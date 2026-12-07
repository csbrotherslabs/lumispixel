# IP5 — Consolidated performance acceptance

Story #1180, PR #1181, base dev. Operator reported 121 Django regression
tests passed in 82.683 seconds after IP4. IP5 tooling and new tests are added;
the acceptance run, browser checks and production readiness are not yet
validated. Do not merge or deploy without explicit approval.

## Single guided run

Use the same verified synthetic development DB and media, authorized accounts,
gallery fixtures and local Worker as IP1/IP2. No real customer data. Do not
run other test traffic or background workers during collection. Verify B2
development prefix and Worker isolation again if any configuration changed.
Stop the previous diagnostic Django server. Keep the existing fingerprint;
do not automatically re-pin changed targets. Restore the approved variables
in the active Windows CMD if necessary:

```bat
set DJANGO_DEBUG=1
set LUMISPIXEL_IP1_SYNTHETIC=1
set LUMISPIXEL_IP1_REMOTE=1
set LUMISPIXEL_IP1_SHARED_GALLERY_DEV_VERIFIED=1
set LUMISPIXEL_IP1_POOL_CONN_MAX_AGE=60
```

The last setting is diagnostic-only. If the previously approved target pin
is missing, verify the infrastructure first, run python -m config.ip1_targets
and set LUMISPIXEL_IP1_TARGET_SHA256 to the locally printed value.
Do not send the fingerprint or credentials. The remote/shared flags are
for the previously verified remote setup only. Local-only resources can
omit them and omit the pool experiment if not applicable.

The runner starts and stops the guarded Django process itself, checks the
port is free, and uses Playwright's Chromium in a visible browser. Start
the existing dev Worker separately if required. Install Chromium only if
not already installed (Playwright is in requirements.txt).

```bat
git pull --ff-only origin feat/internal-performance-optimization
python -m playwright install chromium
python manage.py test apps.dashboard.test_ip4_performance apps.dashboard.test_ip3_performance apps.dashboard.test_dashboard apps.galleries.tests apps.core.test_internal_performance apps.core.test_ip1_targets apps.core.test_ip2_shared_performance apps.core.test_ip5_acceptance --settings=config.settings_test
python scripts/ip5_acceptance.py
```

For each prompt, navigate in the same automation browser tab to the specified
page using the normal application UI, and press Enter in CMD once. Use actual
authorized links, not guessed identifiers. Sign in normally when a fresh role
browser context opens; credentials are not read by the script. Capture the
final page after any redirect; never paste a token into chat. Navigate to
the diagnostic server only, not production. Press s to skip unavailable cases.
If a case fails, the report records the reason; do not mark skipped or
not-exercised cases as passed. Capture the actual All Galleries page,
gallery overview, Photos tab and album page; use a gallery with more than
60 real media files if available. For delivered designs, use the corresponding
existing authorized synthetic gallery for each design; do not change the design
on real customer galleries. If unavailable, skip rather than seed remote data.
Leave the browser visible during measurement.

The runner makes six measured navigations per case, using the first as a
warm-up and reporting the remaining five as warm samples. Manual capture
itself has already opened the page; no cold-process claim. Fixed viewport
1440x900, no throttling, service workers blocked, ordinary browser cache.
The sample settles for two seconds after the load event. Each result is
correlated with exactly one matching successful server HTML event during
its log interval; redirects, missing/ambiguous events and wrong designs
are rejected. New fixed diagnostic tab labels distinguish gallery overview
and Photos. Browser smoke checks run after measurements, not within them.
Normal invitation/gallery analytics and audit writes may occur; no
destructive actions or financial mutations are automated.

Optional targeted run (only if evidence warrants more observations):

```bat
python scripts/ip5_acceptance.py --cases gallery_photos delivered_standard --samples 51
```

This collects up to 50 warm samples per case. Do not routinely run this
against audit-heavy routes. The old baseline had insufficient samples and
no tab/fixture labels; a matched 50% p95 reduction cannot be certified
from historical medians. Route-level comparison in the report is descriptive,
not a matched benchmark. For the original baseline comparison, report actual
fixture equivalence separately; don't infer it from response sizes alone.

## Evidence captured

- Backend app/SQL times, counts, HTML bytes, connection setup and health,
  route/variant/tab, connection age and storage/target mode.
- Navigation TTFB, DOMContentLoaded/load, LCP and CLS observed within the
  fixed window, long-task blocking above 50 ms in the window (not Lighthouse
  TBT), DOM/photo-card counts, first visible loaded grid thumbnail if already
  in the viewport, observable resource transfer sizes/counts, image failures,
  page exception counts without messages. Cross-origin resource transfer
  sizes can be unavailable or cached; zeros are not proof of zero transfer.
- Non-destructive smoke checks: current-page selection, cross-page persistence,
  clear and matching selection; album selection, bounded pages; four design
  browser/next-page behavior, preview load, album/favorite filter transitions.
  Some checks require >60 images, albums and enabled favorites. Missing
  prerequisites are recorded as not exercised. No assertions about destructive
  browser bulk actions or expired CDN behavior based on these checks.
- The expanded local test suite creates 10,000 synthetic metadata records
  without media upload, tests query-count growth, last-page bound,
  all-matching selection cap and four client designs. It does not demonstrate
  throughput or successful transfer of 10,000 actual files.

## Bounded connection probe

After the browser runner finishes (server stops), with the same approved
variables and connection age 60, run:

```bat
python scripts/ip5_pool_probe.py
```

Two concurrent thread-local database connections, five SELECT 1 operations
per worker, explicit request-style close_old_connections before and after.
Reports actual client connection object reuse, timings and failure counts,
then closes connections. No SQL text, credentials or endpoint names emitted.
This does NOT establish deployment pool capacity, Gunicorn worker concurrency,
timeout recovery or transaction/session-state safety under production load.

## Share results

Upload only the timestamped tmp/ip5/ip5-report-*.json and tmp/ip5/ip5-pool.json
plus consolidated test result. Do not upload server logs, traces, screenshots,
HAR, cookies, browser state, signed URLs, names or IDs. tmp/ is gitignored.
Do not clear prior safe IP1/IP2 JSONL files. Record fixture equivalence and
skipped roles/designs without identifiers. Clear diagnostic environment variables
after collection.

## Acceptance matrix

| Gate | Required | Current |
|---|---|---|
| Regression suite | all requested tests pass | 121 passed pre-IP5; rerun pending |
| Warm app median | dashboard/schedule <=800 ms; directories/client/internal <=600 ms; workspace detail <=1200 ms; delivered <=1000 ms | pending |
| Query count | target >=50% reduction where feasible, matched workload | pending |
| p95 | >=50% reduction on matched sufficient samples | historical baseline insufficient; not established |
| Browser LCP/CLS | <=2500 ms / <=0.1, representative device/cache/network | initial local evidence pending |
| Lighthouse TBT | <=200 ms | not measured by runner |
| 10,000 photos | bounded metadata/DOM and real-media behavior | metadata test pending; real-media fixture separate |
| UI and security | all four designs, selection, scope/permission, finance, audit, expiry, mutation semantics | prior Django tests passed; IP5 evidence pending |
| Connection lifecycle | bounded probe plus deployment worker/pool capacity and failure recovery | probe pending; staging required |
| CDN/media | real derivative delivery, fallback, expiry, edge latency | local Worker evidence only; staging required |

No production connection lifetime setting was changed. Test failure, wrong
route, skipped case or missing metric is not success. If median targets are
not met, use matched logs and query plans to decide next corrections rather
than remove authorization or add speculative indexes. No merge until owner
reviews evidence and explicitly approves. 

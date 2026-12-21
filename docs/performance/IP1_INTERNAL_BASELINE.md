# IP1 — Internal performance baseline (#1180)

Baseline source: dev at 4eca76893e8393e165288a6dd9df9dec70f48f4b.
This is a diagnostic change only. No runtime results or speedup are claimed.

## Source observations / hypotheses

| Priority | Source | Verified structure, not latency | Measure / candidate phase |
| --- | --- | --- | --- |
| P0 | config/settings.py; core/context_processors.py:marketing_pricing; premium_navigation.py | Marketing pricing is a global context processor; private routes generally fall through to catalog reads (plan plus prices/allowances prefetches). | pricing phase query count/duration, verify actual private template consumers before gating in IP2. |
| P0 | core/context_processors.py:studio_navigation; core/public_navigation_data.py; dashboard/access.py; studio_middleware.py; studio_urls.py | Public snapshot is limited to three marketing routes; workspace access already has request-local reuse but navigation can construct additional StudioAccess instances and independently query membership/role grants. Legacy and scoped dispatch differ. | Compare owner/member, legacy/scoped; navigation queries, pre-view, auth and remaining view cost. IP2. |
| P0 | dashboard/views.py:_dashboard_context | Shared workspace context queries latest accessible booking and gallery count, builds navigation and summary even on other modules. Dashboard also runs build_dashboard, build_onboarding and build_storage_summary. | Compare simple/heavy pages and verify which context is consumed. IP2/3. |
| P1 | notifications/templatetags/notification_tags.py; clients/views.py:dashboard | Notification tag counts unread absent public snapshot; client dashboard separately counts all and unread, materializes available invitations (gallery, photographer and photographer user are already joined). | Check notification phase, invitation volume and HTML bytes; do not assume invitation N+1. IP2/3. |
| P1 | internal_ops/views.py:dashboard | Employee count query inside each department iteration, plus overall count; required access audit write and employee access recording. | Small/large department count and query slope; preserve both writes. IP3. |
| P1 | dashboard/views.py:album_workspace; galleries/views.py:_paginate_client_gallery_photos, _prepare_client_gallery_content; galleries/models.py:thumbnail_url | Workspace album passes memberships without a visible pagination boundary in the view. Delivered galleries already paginate photos, attach album metadata and sign thumbnail URLs; do not assume all photos are downloaded or signing is the culprit. | Measure HTML/grid size, template time, photo signing/media requests, first grid and preview; inspect all four templates. IP3/4. |
| P0 | config/settings.py | Database URL defaults to connection age 0 in DEBUG / 60 otherwise, health checks enabled; transaction pooling forces age 0. SQLite fallback exists. | Record effective connection policy and observed connect/health calls; do not change pooling or infer production behavior from local. IP2. |

## Start the synthetic baseline

Use only a **dedicated, isolated synthetic development** database and media
with synthetic users, studios, photos, invoices and audit records. Do not use
production, copied real customer data or a tunnel to production. Stop background
workers. The local mode remains available. The owner has approved the isolated
remote development PostgreSQL/B2 environment for synthetic testing. The remote
mode requires DEBUG, dev media, explicit remote acknowledgement and a pin of
effective connection/pool and storage routing. Production-labelled targets and
known production media hosts are rejected except for the exact legacy gallery
bucket described below. The pin is a configuration change
guard, not proof of isolation; verify all resources, including separate upload
buckets if enabled, using their provider consoles before generating it. Never
re-pin automatically at each startup. No credentials are included in the pin.
Normal connection lifetime, pooler, media signing and storage settings are retained.
Email, Celery and cache remain isolated; the public profiler is disabled and
visual-search remote DB is disabled. This is not the full production topology.

Windows Command Prompt, from the repository root:

```bat
git fetch origin
git switch feat/internal-performance-optimization
git pull --ff-only origin feat/internal-performance-optimization
python manage.py test apps.core.test_internal_performance apps.core.test_ip1_targets --settings=config.settings_test
set LUMISPIXEL_IP1_SYNTHETIC=1
set LUMISPIXEL_IP1_REMOTE=1
python -m config.ip1_targets
```

Copy the printed 64-character fingerprint into the following variable locally.
Do not change normal database URLs, credentials or bucket names.

```bat
set LUMISPIXEL_IP1_TARGET_SHA256=PASTE_FINGERPRINT_HERE
python manage.py runserver 127.0.0.1:8765 --settings=config.settings_internal_performance --noreload --nothreading 2> ip1-server.log
```

### Legacy shared gallery bucket and local Worker

The original gallery storage uses `lumispixel-production-media` with
`private/dev/` and `private/prod/` prefixes. For the exact legacy bucket only,
verify in B2 that both Django and the gallery Worker use credentials scoped to
the bucket and the `private/dev/` name prefix, and that the Worker accepts only
development paths and a development signing secret. A bucket name, Django
prefix, or fingerprint alone does not establish isolation. If credentials or
the Worker can reach production objects, stop and use development-scoped keys
or a separate development bucket. Never paste keys into chat or logs.
After verifying, run in the same Command Prompt before starting the server:

```bat
set LUMISPIXEL_IP1_SHARED_GALLERY_DEV_VERIFIED=1
```

The exception requires the exact known gallery bucket, dev storage environment,
and either `https://media-dev.lumispixel.com` or `http://127.0.0.1:8787`.
Only the exact loopback gallery Worker endpoint may use HTTP; B2 and site media
must still use HTTPS. Start the existing development Worker separately if using
port 8787. Do not point the Worker at production. No exception is made for user
upload buckets or production endpoints. The flag is an operator attestation,
not automated verification of B2 key capabilities or Worker configuration.
Local Worker observations do not measure deployed Cloudflare edge latency.

For local-only resources omit the remote acknowledgement and pin. The settings
profile does not seed fixtures. Do not reset or flush an existing database.
Use http://127.0.0.1:8765/ and sign in normally. Single-thread runserver permits
controlled sequential observation, not throughput measurement. Start a fresh
process for cold-process observations; do not force-close database connections.
If startup rejects the pin or a target, inspect the configuration privately;
do not disable the guard. On completion, clear the IP1 variables, including the shared-gallery verification flag if set.

## Route matrix

Use actual permitted test links from the UI, not guessed IDs/tokens. Each role
gets a separate browser profile and run label; use real application authorization.
First pass: one cold navigation and five warm navigations on each of the six
priority cases below. Expand only on evidence. Keep initial and subsequent
navigation separate; do not follow redirect timing as if it were a final 200.
A gallery link can redirect or issue a token, and internal GETs may create audit
records; use synthetic data and sequential low-volume requests only.

| Case | Route | Role |
| --- | --- | --- |
| 1 | /photographer/workspace/ or actual scoped dashboard | owner |
| 2 | workspace gallery list + gallery detail (separate labels) | owner |
| 3 | same permitted scoped gallery detail | restricted assigned member |
| 4 | /client/dashboard/ | verified client |
| 5 | delivered gallery via invited link, then stable link as authorized | client/owner |
| 6 | /internal/ | authorized employee |

Next coverage: workspace album, clients/list/detail, CRM/leads, bookings/detail,
calendar, financials/invoices, team and workflows; internal customers, tickets,
employees, approvals, audit, system, AI/storage/billing, automation/email;
delivered gallery Standard, Story, Masonry and Cinematic. Add unauthorized
access checks separately (never treat 302/403/404 as successful pages).

Use paired small/large fixtures, e.g. 10 vs 500 gallery/client/booking records,
10 vs 1,000+ photos, 3 vs 20 departments. Record actual counts and page size;
do not assume seeded counts. Keep role, permissions, selected tab, gallery
design, data size, request method and environment constant within a sample.
For the slowest cases only, collect sufficient matched sequential samples
(e.g. 50 when audit/write effects are acceptable) for empirical p95. Report
median and sample count on small samples, not an unstable p95.

## Reading the diagnostic output

Only copy lines whose JSON event equals internal_request_timing; do not share
the entire console log, database logs, browser HAR, screenshots containing real
data, signed URLs, access tokens, headers, cookies or raw SQL. The profiler logs
fixed route/variant/status, app time, HTML bytes, query count and SQL execution
duration, inclusive cursor/connect/health timings and counts, connection policy,
natural lazy authentication, existing context phases, and top-level rendering.
No diagnostic response headers are added. Phases are nested and **not additive**.
Health count is invocation count (not necessarily a network health check);
SQL count is execute/executemany call count, not rows/statements inside a batch.
SQL time excludes fetching/ORM work; cursor can include connection/health.
Pre-view includes middleware before view dispatch; view-to-response includes
view decorators, work, rendering and response middleware. Auth may run in either
depending on lazy access. Template timing excludes template lookup; rendering
includes context processors. Streaming body transfer is not measured by app_ms.
The instrumentation resolves routes once additionally before app timing and
adds small overhead. It does not alter cache headers or authorization.
Default DB policy describes default alias, while DB measurements aggregate aliases.

PowerShell in a separate terminal, after stopping the server:

```powershell
Get-Content ip1-server.log | Where-Object { $_ -match '^\{"event":"internal_request_timing"' } | Set-Content ip1-safe.jsonl -Encoding utf8
```

Keep each role/fixture run in its own file or note the sample ranges. Return
only the safe JSONL plus role/fixture/environment labels and browser metrics.
If no events appear, check the diagnostic settings module, real route and GET
method; do not enable raw SQL logging.

## Browser and media measurements

Use authenticated browser DevTools against synthetic data. Note device,
viewport, CPU/network throttling and cache state; collect navigation TTFB,
LCP, CLS, TBT (Lighthouse, where available), document transfer bytes, request
counts and transferred bytes for CSS/JS/images, long tasks, first usable
content and first visible thumbnail grid. Measure full-size preview separately
from initial gallery. Note failures and redirects by status/type only.
Do not export raw HAR/trace with URLs/tokens or cookies. Local media can only
establish local rendering behavior; the approved remote synthetic development
mode supports B2/Cloudflare and managed PostgreSQL observations. Production
origin/edge behavior still requires a separately approved staging comparison.
Static/CDN hits are outside the application measurements.

## Exit criteria

- Baseline matrix with actual role, dataset size, samples, response status,
  app/DB/render phases and browser observations.
- Ranked measured bottlenecks; query slopes and safe query-plan review if
  warranted; distinguish CPU, SQL, connect, transfer and frontend.
- Select IP2 candidates from evidence; no changes to pricing/authorization,
  financial calculations, biometric policy, audit, cache, or media expiry in IP1.
- One focused test pass before collecting data; consolidate regression testing
  in IP5. No merge or deployment without explicit approval.

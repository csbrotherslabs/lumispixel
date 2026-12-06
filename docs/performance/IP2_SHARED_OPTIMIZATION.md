# IP2 — Coordinated shared optimization (story #1180, PR #1181)

Initial IP1 data: operator-supplied sanitized JSONL, 67 HTTP 200 requests, 61 HTML
documents. All workspace observations were scoped; other routes direct.
Local synchronous Django server against remote synthetic PostgreSQL (transaction
pooling, CONN_MAX_AGE=0), B2 and local gallery Worker. Not a production benchmark.
Do not commit raw traces, URLs, SQL, signed media, credentials or customer data.

| Route | Samples | Median app ms | Median SQL calls |
| --- | ---: | ---: | ---: |
| Workspace dashboard | 6 | 3839.03 | 46 |
| All galleries | 6 | 2814.81 | 23 |
| Gallery workspace | 10 | 5175.71 | 48 |
| Clients | 8 | 2311.60 | 21 |
| Schedule | 7 | 3276.80 | 28 |
| Client dashboard | 7 | 2403.94 | 18 |
| Delivered gallery | 7 | 4220.74 | 37 |
| Internal dashboard | 10 | 2534.69 | 25 |
| Gallery photo media | 6 | 2779.61 | 6 |

HTML totals: app 209413.91 ms; SQL execute 155131.55 ms; connection setup
41859.11 ms (combined 94.07% of app time); 183 pricing calls. All 67
requests established a connection. This excludes streamed response body,
browser paint and deployed CDN latency. SQL timings include remote execution
and round trips; they do not distinguish network vs server time. Dataset sizes,
role comparisons and reliable p95 remain pending.

## Implemented first batch

- Pricing: explicit allowlist of audited workspace/client/gallery/internal
  documents, return empty display catalog; public homepage/pricing, billing
  and other legacy routes preserve their existing contracts.
- Navigation: skip unused studio/internal navigation only when the rendering
  view marks the audited standalone gallery/gate or internal command center.
  No change to authentication, tenant resolution, token verification or
  permission checks. Fresh enumeration retained on workspace-switcher pages.
- Shared workspace context: omit the unrendered legacy business snapshot and
  overview aggregates for audited modern pages; avoid computing studio-wide
  cards that are always discarded for members. Unknown owner pages keep the
  legacy context. Required page data and real dashboard builders remain.
- Client dashboard: reuse resolved profile, aggregate total/unread counts,
  and share the unread value with navigation in the same read-only request.
  Notification tag reuse checks the user ID and is limited to GET/HEAD.
- StudioAccess: reuse configured grant rows on the same access object; retain
  all legacy/explicit scope checks, owner protection, fresh access resolution.
- Internal command center: filtered count annotation replaces one employee
  count per department. Total active employees still counts all departments
  (including null/inactive department). Both audit/access writes retained.
- Connection experiment: optional 0–60 second connection lifetime exclusively
  in settings_internal_performance. Requires existing safe transaction pool
  settings, server-side cursors disabled, automatic prepares disabled and health
  checks on. Ordinary settings unchanged. No production rollout yet.

## Validation

All focused contracts are in apps.core.test_ip2_shared_performance; existing
IP1 target guard and profiler tests remain. These were added, not executed in
the connector environment. Run a single consolidated local test command:

```bat
python manage.py test apps.core.test_internal_performance apps.core.test_ip1_targets apps.core.test_ip2_shared_performance --settings=config.settings_test
```

Keep the prior JSONL immutable. Use the same authorized synthetic accounts,
tabs, dataset and media Worker. Stop the previous diagnostic server first.
Keep existing IP1 approval variables and fingerprint; the bounded experiment
does not change target identity.

For the first compact comparison, set the pool lifetime to 0, launch the same
single-thread diagnostic server, and visit the same workspace dashboard,
gallery workspace and client dashboard three times each. Stop. Repeat the
same three routes with lifetime 60, refreshing promptly within that window.
Keep logs separate. This compares code changes vs the initial baseline and
the connection experiment vs the new zero-age version; it is not a p95 or
load/concurrency test. Actual settings are logged per request.

```bat
set LUMISPIXEL_IP1_POOL_CONN_MAX_AGE=0
python manage.py runserver 127.0.0.1:8765 --settings=config.settings_internal_performance --noreload --nothreading 2> ip2-zero.log
```

After stopping the first server:
```bat
set LUMISPIXEL_IP1_POOL_CONN_MAX_AGE=60
python manage.py runserver 127.0.0.1:8765 --settings=config.settings_internal_performance --noreload --nothreading 2> ip2-reuse.log
```

Export only fixed internal_request_timing JSON events, using the existing
sanitization procedure. Do not send raw logs. Clear the experiment variable
after use. No pooler or production deployment changes until connection limits,
worker/thread counts, transaction behavior, expiry and health recovery are
verified under representative concurrency. Single-thread connection reuse
does not demonstrate production worker behavior.

## Remaining coordinated work

Review measured before/after results. Then target page-specific query slopes
and actual query plans, media open/proxy timing, gallery tab/render scope,
pagination and payload size. Do not remove audit events, biometric/privacy
checks, access-token expiry, authorization, financial source-of-truth rules
or cache isolation. Final browser metrics and consolidated regression checks
are IP5. No merge/deploy without approval.

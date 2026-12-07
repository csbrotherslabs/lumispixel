# IP3 — Page-specific backend optimization

Story #1180; coordinated draft PR #1181. No merge or production rollout.

## Evidence

The operator's IP2 comparison (reported in the performance review) recorded
24 requests at connection age 0 and 26 at age 60. The 60-second run opened
three connections, compared with 24 in the zero-age run. All 50 responses
returned HTTP 200. Pricing reads were absent from the measured HTML documents.
Comparable response medians with reuse: workspace dashboard 3.008 s (one
comparable sample), gallery detail 4.089 s, client dashboard 1.614 s.
These are local-to-remote synthetic observations, not production or p95
benchmarks. SQL round trips remain the predominant measured HTML cost.

## Implemented batch

- Gallery workspace: only the selected tab retrieves its forms, permissions,
  photo/album list, store pagination, invitations or activity history.
  Overview assignment options remain on overview. POST mutation prerequisites,
  action permission checks, access guards, scoped reads and CSV filters remain.
  Unsaved defaults are still not persisted by GET.
- Photos: reuse the already authorized gallery on evaluated photo objects
  after the existing consistency-filtered read. Preserve distinct interaction
  counts and search/sort behavior. Photo-grid pagination is deliberately
  deferred because it changes selection/preview workflows.
- Albums: load cover photo and owning gallery in the same query; derive
  visibility totals from the existing album list.
- Store: one filtered order aggregate for revenue, total orders and paid order
  count; preserve paid/completed status definition and decimal average.
  Prefetch existing related order items and variants, join order gallery.
- Client access: derive invitation totals from the already displayed list.
- Activity: fetch and paginate only on activity tab, retaining scoped CSV
  export; combine activity counters into one aggregate.
- Photographer dashboard: conditional aggregates for payment periods, invoice
  balances/overdue count, booking periods/upcoming/today, gallery queue/stale
  jobs/storage. Financial permission gates and definitions unchanged.
- Gallery directory: replace all-photo prefetch with a scoped scalar thumbnail
  ID subquery (visible, completed, selected cover first; newest then ID).
  Preserve media authorization endpoint and pagination; five status counts
  become one aggregate.
- Gallery command center: reuse grouped status counts for pipeline denominator,
  ready count, summary cards and presence check.
- Client directory: one filtered aggregate for total/active/new counts.
  Balance calculation remains unchanged.
- Schedule: join photographer and platform-booking relation in the existing
  session query; preserve filtering, prefetched contracts/invoices and
  downstream redaction.

## Validation

New tests: apps.dashboard.test_ip3_performance. These use the local test
database, synthetic objects, actual Django views and query capture. They cover
inactive tab table reads, photo metrics, album covers, store totals, invitation
and activity semantics, CSV, read-only defaults, assigned/foreign access,
cover precedence, summary totals and dashboard financial/booking metrics.
Existing apps.dashboard.test_dashboard provides wider workspace behavior
coverage. Neither new nor existing DB-backed tests were executed by the
connector. The prior 21 focused IP1/IP2 tests passed on the operator's runtime.

Run:
```bat
python manage.py test apps.dashboard.test_ip3_performance apps.dashboard.test_dashboard apps.core.test_internal_performance apps.core.test_ip1_targets apps.core.test_ip2_shared_performance --settings=config.settings_test
```

No extra manual refresh round is requested for this batch. Consolidate the
next browser benchmark with IP4/IP5. Preserve original safe JSONL baselines.

## Deferred

No new indexes without actual query plans; no production connection lifetime
change. Large-photo pagination, selection semantics, signed URL/direct delivery,
media proxy timing, payload/DOM and browser responsiveness remain IP4 work.
Further authentication, booking-specific and query-plan investigation remains
open where evidence warrants it. No claim of measured speedup from IP3 until
the matched benchmark is repeated. Verify role boundaries, write paths and
concurrent pool behavior before merge.

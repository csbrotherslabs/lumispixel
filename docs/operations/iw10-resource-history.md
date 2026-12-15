# IW10 Batch F — resource and historical intelligence

The existing Photographer 360 route exposes an optional resource profile
(section=resources), preserving the existing summary and audit behavior.
Canonical owned workspace resolution and fresh CUSTOMER_READ and
PHOTOGRAPHER_READ authorization precede domain queries. AI, storage,
commercial terms (BILLING_READ + FINANCE_PLATFORM_READ), and costs
(INFRASTRUCTURE_COST_READ) are independently gated. No provider calls or
account provisioning. Storage quota follows Batch D; AI processing follows
Batch B and credit balance follows Batch C. Retained allowance-period
counters are mutable evidence, not historical close snapshots.
Commercial terms display active/pending status, interval, catalog and agreed
amount, never collected revenue. Allocated costs are estimated attribution
by closed month and currency; not added to provider expense. Current terms
cannot establish historic plan assignment, so historical plan-level margins
and per-workspace historic storage remain unavailable.

IW5 capture adds seven resource contracts: billed, reserved and committed
bytes, attempt starts/ends/failures, and prior closed-month reported cost pool
count. Existing definitions unchanged; stock buckets are today only, flow
backfill uses retained attempt evidence only. No second scheduler or
per-workspace dimension explosion. Existing lease, retention, reconciliation
and snapshot provenance are reused. Executive command center exposes three
additional authorized cards. Cost pool count is coverage only, not expense
completeness. Daily history uses the existing bounded snapshot loader,
complete UTC days (7/30/90), no stock sums or reconstruction, stale and
missing evidence explicit. AI attempt volume review uses eight measured
consecutive days, latest >=10 and >=2x prior seven-day mean. This is a
deterministic advisory signal, not ML or forecast. Monthly expense history
reads immutable imports (12 closed months, one currency; default USD).
No historical per-workspace physical storage or future quota forecast,
no plan margin without historical assignment and collections, no live API.

No schema migration or new schedule. Existing IW5 registry sync creates
new definitions during explicit/scheduled capture; no request-time capture.
Focused tests and browser suite added; production and scale verification
remain final acceptance gates.

The fleet quota stock collector shares the same single-statement capacity
read as the Storage Operations overview. Resource profile links appear in
storage and AI balance directories only for actors with both IW6 permissions.
Eight focused tests cover authorization, commercial terms and anomaly coverage.

## IW10.F1 browser fixture correction

Initial local acceptance: 69/69 functional tests passed (33.700 s).
The foundation browser test passed; the consolidated browser test stopped
during fixture creation with Django SynchronousOnlyOperation (19.282 s total).
Create the photographer and workspace in synchronous setUp before entering
Playwright, then use the saved numeric workspace ID in the browser test.
No application logic, viewport thresholds, authorization or async safety
settings changed. Consolidated browser retest required.

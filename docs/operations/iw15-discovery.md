# IW15.1 — Enterprise Reporting & Executive Intelligence Center
Approved scope: 2026-12-17, owner directed proceed with IW15.2. Verified dev
`f7610027c83d65d122117fdb97f4808f7cba8574` (PR #1199). No production data audit.

## Decisions
- Central reporting/distribution layer in internal_ops/reporting. Reuse IW5
  registry, versioned snapshot history, IW6 identity/segments, IW8 support,
  IW9 finance, IW10 resource, IW11 reliability, IW12 automation/email,
  IW13 record-scoped governance and IW14 growth/cohort suppression. No duplicate
  metric engine, operational controls, database warehouse or arbitrary SQL.
- Five sections: Executive Overview, Report Catalog (six business categories),
  Report Library, Scheduled Reports, Report Activity. Preserve internal sidebar
  positions after Command Center and Growth Intelligence. Use existing tokens.
- Thirty-two approved candidate report definitions are listed in the code registry.
  A proposed report is not proof of coverage. Missing source adapters remain
  pending and undiscoverable. Metric permission is independent of reporting
  capability; require all fixed report keys and dependency keys initially.
- Complete UTC days, equal-length preceding comparison, bounded 92-day window
  split into at most two canonical history reads; calendar recurrence/timezone
  policies deferred to scheduling. No fabricated historical stocks, additive
  distinct counts, mixed-currency totals or unsupported ratios.
- Source-observed, stale, unavailable and suppressed states; unauthorised
  definition omitted. Preserve IW14 linked-family suppression even in exports;
  minimum 10 and complete paired observations, no raw linked evidence in report
  projections. Overlapping-window/differencing threat review before activation.
- Versioned report content and lineage per generated version, private artifacts,
  source access rechecked at generation, export, download and distribution.
  For mutable assigned IW13 scope, do not archive/export before revalidation
  is proven. No executive bypass to cases/email or superuser-only finance.
- IW12 AutomationJob requires photographer ownership and DB-only handlers.
  Reuse execution conventions and Celery, do not invent a photographer or make
  external object IO transactional. Report-owned attempts, fenced publication,
  private artifacts, existing email obligations and internal recipient identities.
  Authenticated notification links, no sensitive email attachments. Scheduling
  and distribution inactive until independently approved.
- Preliminary PDF/Excel candidates ReportLab/openpyxl, review dependencies in E.
  No dependencies added now. No production instrumentation or data assertions.

## Batches and acceptance
A: registry, contracts, admission, audit, permissions, bounded source evidence,
additive persistence. B: executive/growth/customer, C: finance/resources,
D: operations/governance, all requiring parity/coverage and source authorization.
E: generation/export/library/schedules/delivery with idempotency, private storage,
retention, revocation, failure and retry validation. F: premium accessible
responsive workspace, preserve sidebar. G: security, concurrency/PostgreSQL,
migration/restore, benchmark, responsive Chromium, final exact-SHA CI.
No discretionary CI until authorized; no merge/deployment without approval.

Initial synthetic targets (not measurements): 1M+ source/snapshot rows, 100k
report runs/artifact metadata, 10k schedules; preview p95 <=750ms, overview
<=500ms, library <=350ms, request acknowledgment <=300ms. Standard PDF <=10s,
10k-row Excel <=30s, 100k-row CSV <=60s. Revisit realistic fixtures and measured
baselines before final acceptance, preserve existing gates. No authorization
or privacy bypass to meet performance targets.

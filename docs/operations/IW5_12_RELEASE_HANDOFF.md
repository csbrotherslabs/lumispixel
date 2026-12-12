# IW5.12 — Final handoff and release decision

## Decision
IW5 implementation and documentation complete on feature branch. Owner-reported local automated acceptance passed. Recommend eligible for owner review for integration into dev with scheduling disabled, not production release or scheduling approval. Merge not performed. No explicit waiver of performance or infrastructure gates. Feature code acceptance baseline: 65322d68997ec8c912bdb88e112a2c5f626ce471; final handoff changes documentation only.

## Evidence register
Owner-reported results, in requested command order:
| Suite | Tests | Seconds | Result |
|---|---:|---:|---|
| Focused intelligence | 65 | 36.826 | OK |
| Full internal regression | 269 | 328.757 | OK |
| Browser | 1 | 25.992 | OK |
| Moderate scale | 1 | 16.540 | OK |
| Full scale | 1 | 135.454 | OK |
| Total executions (overlap) | 337 | 543.569 | OK |

Scale labels inferred from command order; no IW5_SCALE payload provided to independently confirm mode. Moderate target 10k customers/1k workspaces/10k audit events/180 historical days; full target 100k/10k/1M/400 days. Scale test assertions enforce <=15 dashboard SQL queries, one snapshot query and selected source totals. Default benchmark does not enforce latency. No IW5_BENCH data supplied: p95 <=400ms remains unverified, not waived. No independent compile/check/migration output supplied. Browser run covers 1440/1024/768/390/320, keyboard navigation, period controls, daily tables and no-JS fallback; no manual screenshot or screen-reader review supplied. Test counts overlap, not unique tests. Assistant did not execute owner tests.

## Delivered architecture
- 89 versioned contracts in 11 domains, 4 persistence models (MetricDefinition, MetricSnapshot, MetricAggregationRun, MetricAggregationLease), migrations internal_ops 0011 and 0012.
- 32 dashboard KPI types, eight attention indicators, four daily charts; 7/30/90 closed UTC day reporting; current stock observed today, separate from historical flow cohorts; permission-filtered read model, no request-time source aggregation or dependency probes. Scoped audit and access writes retained. No external chart library.
- Collection every 900 seconds only when enabled. PostgreSQL repeatable-read scheduled transaction with coordinator lock, slot fence, prior observation preservation and failure tracking. Manual/backfill captures do not promise same isolation. Historical flows are retained as observed, not immutable event history. Missing days remain unavailable, same-run weighted components, currency separation, no reconstructed stock. Backfill max seven closed days per invocation, superuser only; no automatic catch-up. 400-day retention proposal, preview only.
- Global metric access follows registry capability; finance, automation/email remain superuser only. Scoped support/system/approval users do not gain global snapshots. No new grants. Accounting diagnostics compare equations, not certify opening balances, missing events or unknown adjustment signs.

## Integration into dev (owner authorization required)
Before merge verify branch/PR head and base, CI status, merge conflicts, review changes and inherited IW2–IW4 blockers. Confirm schema checks and migration consistency in test settings. Keep IW5_AGGREGATION_ENABLED=False. No production deploy or activation implied by dev merge. For local/dev schema migration use explicitly verified environment and normal migration process; test runner creates isolated database automatically. Do not run production migration from this runbook without separate approval. Review migrations 0011/0012, backup, lock/space costs, rollback and access restrictions before any deployment.

## Staging activation sequence (not performed)
1. Confirm isolated staging PostgreSQL/Redis TLS/broker and worker configuration, no production credentials or external sends. Verify migration plan and backup, schema and CI. Keep scheduler off initially.
2. Review matched benchmark with IW5_BENCH/IW5_SCALE, execution plans, database/pool capacity and worker costs. Run real worker/broker recovery, transaction interruption, midnight rollover, and concurrent execution checks. Require manual visual/accessibility review.
3. After explicit staging approval, set IW5_AGGREGATION_ENABLED=True for Beat and worker settings, restart the applicable services through the established deployment process. Verify registered task apps.internal_ops.tasks.aggregate_intelligence and 900-second schedule. Observe two or more slots, check run status and lease last_slot/last_success_at/last_error_code, snapshot values and unavailable counts. Partial is expected for unsupported contracts; distinguish from capture failure. Check resource consumption and freshness. No automatic historical gap filling.
4. For manual repair only, approved superuser context may call intelligence_aggregation.backfill(user, Period(start,end)) with aware UTC closed day boundaries, max seven days; review source retention, scope, and reconciliation first. No stock reconstruction; no arbitrary broker parameters. Use retention_preview and ai_accounting_diagnostic for read-only checks, never auto-correct balances or delete rows.
5. On failure disable flag in Beat and workers, restart/reload configuration using deployment procedure, confirm no newly scheduled work; already running transactions may finish. Do not purge shared queue or terminate unrelated jobs. Preserve snapshot/run evidence and prior valid data; verify stale states and investigate. Re-enable only after root cause and explicit approval. For application rollback use prior approved artifact with scheduler off; retain additive schema by default after compatibility check. Do not reverse migrations that would delete intelligence data without separate backup and authorization.

## Residual risk / release gates
- Local measured p95 and full-mode confirmation missing. Obtain output or rerun with IW5_STRICT_LATENCY=1, then matched disposable remote benchmark, concurrency and browser LCP; do not use total suite time as latency. Inspect query plans and worker throughput.
- Actual Celery/Redis outage, kill/redelivery, and staging recovery not validated; task direct-call tests are not broker tests. Confirm source coherence around midnight and scheduling capacity. Production flag remains false.
- Full financial record drilldowns/provider revenue and ledger provenance belong to IW9, AI resource economics and adjustments to IW10, infrastructure dependency evidence IW11, automation/email operational acceptance IW12. Unsupported metrics stay unavailable; no invented revenue/SLA/quota/cost. Final integrated security/performance and release checks IW17/IW18. Historical catch-up and retention approval explicitly deferred, no deletion.
- Manual visual contrast/screen-reader acceptance, CI/branch protections, legacy approvals/employee assignment remediation and inherited IW2/IW3/IW4 operational controls remain open. No approval or certification inferred from local tests.

## Next story
IW6 — Customer and Photographer Operations. Start from explicitly approved dev head after IW5 integration. Preserve IW2 access/scoping, IW3 performance budgets, IW4 shared design, IW5 metric contracts. Audit customer/photographer account lifecycle, search, filtering, status, detail views, support relationships, tenant consistency and privacy-safe projections; inventory workflows and propose phased implementation before edits. Keep existing historical metric definitions versioned; do not broaden access or enable production scheduling. Do not merge until owner authorization.

Reference: IW5_HANDOFF.md (implementation history); IW5_11_ACCEPTANCE.md (test and benchmark commands); IW1-IW2_HANDOFF.md, IW3_HANDOFF.md, IW4_HANDOFF.md (inherited conditions).

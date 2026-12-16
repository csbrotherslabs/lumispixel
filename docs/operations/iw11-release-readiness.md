# IW11.18 — Consolidated acceptance and release readiness

## Acceptance matrix (candidate commit, not an implementation-complete claim)

| Phase | Gate | Evidence |
|---|---|---|
| 18.1 | Monitoring contracts, lifecycle, historical aggregation, IW5 integration and existing regression | PostgreSQL focused IW11 suite and full Django PostgreSQL/SQLite suites |
| 18.2 | Clean migrations, model drift, restore, concurrency, fencing, authenticated admission | Migration/restore gate; Django PostgreSQL job |
| 18.3 | Employee scope/revocation, forged ingress, replay, quota, sanitized failures, recovery gates | Focused IW11 hardening and existing security regression |
| 18.4 | Shared shell, all six sections, mobile/tablet/desktop, aligned controls, drawers | Chromium acceptance; actual user visual review remains required |
| 18.5 | 1M+ raw observations, 10k+ incidents and alerts, baseline/candidate comparison, p95/query budgets, <15s rollup | iw11-scale.log, iw11-release-evidence.json |
| 18.6 | Simulated application/ingress outage, independent notification, signed spool replay, incident recovery, stale state, poison event handling | test_iw11_release_acceptance and existing isolated dependency/collector suites |
| 18.7 | Deployment/rollback runbook and disabled-by-default external integrations | This document plus Batch A–G runbooks |
| 18.8 | All required checks on exact candidate SHA, no unexplained skips, user-approved release | GitHub PR #1195; no automatic merge |

CI performs existing suites, not eight separate user-run cycles. The dedicated IW11 PostgreSQL suite must not skip. Benchmarks are synthetic and server-side, not production guarantees. The validator checks every expected page and capture record and refuses incomplete or nonfinite measurements. Do not lower budgets to manufacture passing results. Record failed gates, fix the cause, rerun the candidate. A cancelled or pending workflow is not a pass. A missing artifact is not proof of success.

## Safe staged rollout (approval required; not performed)

1. Verify latest required CI on exact SHA and visual approval. Review migrations 0026–0031, capacity thresholds, notification routing, data retention and migration/index build impact. Take a verified database backup and rehearse restoration before deploying to a shared environment.
2. Apply migrations before starting code that queries new tables. Keep automatic monitoring, reliability, loopback, queue and Redis capacity flags disabled until reviewed. Existing manual request dispatcher and incident task are scheduled separately; ensure worker/Beat deployment matches runbook and do not infer health from queueing alone.
3. Enable reviewed internal sources in staging; verify request coalescing, database budgets, worker routing, timestamps and latest evidence. Do not use real customer payloads for monitoring. Verify independent collector placement outside the application failure domain, restrictive edge access, TLS, distinct credentials per source/environment, correct clock synchronization and approved synthetic CDN object.
4. Configure independent notification and heartbeat receiver separately from LumisPixel; test alert, recovery, missed heartbeat, signing key rotation, outage replay and rate limiting in staging with synthetic data. No provider/edge resources are provisioned by this PR. Never log secrets, raw provider errors or topology. Provider pool telemetry, queue age, application error rates and other unavailable evidence remain explicitly unverified.
5. Verify IW5 schedule consumes retained daily rollups; confirm no fabricated historical availability and distinguish coverage from uptime. Inspect actual timings and restore plan before requesting dev merge or production release.
6. Rollback: stop external collector timers and disable optional flags, pause relevant worker schedules as appropriate, revert application code to the last compatible release; preserve additive tables/observations. Do not reverse migrations or delete incident history in a live database without a separately approved restore/data plan. Restore only from verified backups if required. Monitor external alert/heartbeat channel independently throughout.

Collector delivery retries transient/credential failures and counts permanent protocol rejections (400/409/413/415) in a local cumulative counter instead of blocking newer evidence. A rejected batch is a data-loss condition, not success; investigate counter increases. External webhook delivery remains best-effort, and no live infrastructure failure rehearsal is represented as completed.

## Release status

Implementation and acceptance wiring are committed; runtime acceptance and measured performance must be checked on the final candidate. No merge, deployment or external provider changes are authorized by this batch.

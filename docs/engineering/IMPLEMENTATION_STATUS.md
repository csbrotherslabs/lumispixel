# Current engineering status and handover

Last verified: 2026-12-18. Rolling snapshot; verify live refs and PRs before work.

| Item | Verified state |
| --- | --- |
| dev baseline | `597c5a004863c7c5b145f2a07c244c3d92b4cec7`, verified IW16 merge via PR #1202 |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197); historical evidence in [IW13 Batch E](../operations/iw13-batch-e.md) and PR handover |
| IW14 | Merged via [PR #1199](https://github.com/csbrotherslabs/lumispixel/pull/1199), accepted PR head `ecf517c44af35941366e61eae19bf6e6018c69cf`; 34 targeted local tests owner-reported passing, 12 CI checks independently verified successful, historical migration rehearsal skipped. See [IW14 Batch F](../operations/iw14-batch-f.md) for historical limitations. Growth Intelligence premium follow-up merged via [PR #1200](https://github.com/csbrotherslabs/lumispixel/pull/1200); 9/9 owner local tests and visual approval, 7 applicable CI workflows / 10 jobs independently verified, including PostgreSQL 18, SQLite, Chromium, concurrency and scale; [CI acceptance evidence](https://github.com/csbrotherslabs/lumispixel/pull/1200#issuecomment-7836372901). Full dark mode deferred until after client product addition. |
| IW15 | [PR #1201](https://github.com/csbrotherslabs/lumispixel/pull/1201) confirmed merged. Final accepted head `58164731051890d9238db560733751b85bc3badb`, 12 successful checks, one inapplicable legacy PR1175 rehearsal skipped. [Final Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50279108386) independently verified PostgreSQL 18 (job retains historical 16 name), SQLite, Chromium, IW14/IW15 concurrency, migration and scale steps. See [IW15 Batch G](../operations/iw15-batch-g.md) for historical evidence and limitations. No production activation. |
| IW16 | [PR #1202](https://github.com/csbrotherslabs/lumispixel/pull/1202) merged into dev; accepted head `db8d855312033cbf90a4e4838e4986d4ed003e31`. [Final CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50415995187) PostgreSQL 18, SQLite, Chromium, integration/security, races, synthetic scale and full regression passed; seven successful workflows / ten successful jobs verified, branch-specific PR1175 rehearsal skipped, IW12 baseline comparison step skipped (verify applicability). Historical failures and corrections remain in [Batch G](../operations/iw16-batch-g.md). No production certification. |
| IW17 | [Batch A](../operations/iw17-batch-a.md) owner-reported 46/46 and 69/69 passing, migration drift none; local SHA/backend unprovided. Batch B authorized on same branch from verified parent `1063ce2f66ab7278938150087a827e11852a8f38`. [B](../operations/iw17-batch-b.md) adds 26 read scenarios across all 15 module destinations, two support scenarios, 100/1000 populations, privacy-minimized metrics, connection snapshots, plan/cursor evidence and six passing scratch pure tests. Full isolated PostgreSQL measurement pending; no runtime optimization without evidence. A dependency/staging review remains open. Await owner review before C. |
| Merge/deployment | No IW17 merge into dev, discretionary CI, production deployment, scheduling, external delivery or live workflow activation authorized. |

## Resume IW17
Read [Batch B](../operations/iw17-batch-b.md), [Batch A](../operations/iw17-batch-a.md) and engineering protocol. Verify feature HEAD, execute isolated PostgreSQL benchmark and collect sanitized IW17_* evidence and exact test results. Investigate proven regressions before C approval. Preserve historical security, performance and recovery gates. Final CI remains frozen until authorized acceptance.

## Milestone update format
Replace rolling snapshot at meaningful milestones; preserve detailed history in
canonical story records. Record date, scope/non-goals, verified base/branch/
candidate/PR, contracts, exact checks and results/caveats, unresolved risks,
approval, merge and deployment separately. Never include sensitive data or logs.

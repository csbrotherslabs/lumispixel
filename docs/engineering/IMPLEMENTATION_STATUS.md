# Current engineering status and handover

Last verified: 2026-12-18. Rolling snapshot; verify live refs and PRs before work.

| Item | Verified state |
| --- | --- |
| dev baseline | `597c5a004863c7c5b145f2a07c244c3d92b4cec7`, verified IW16 merge via PR #1202 |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197); historical evidence in [IW13 Batch E](../operations/iw13-batch-e.md) and PR handover |
| IW14 | Merged via [PR #1199](https://github.com/csbrotherslabs/lumispixel/pull/1199), accepted PR head `ecf517c44af35941366e61eae19bf6e6018c69cf`; 34 targeted local tests owner-reported passing, 12 CI checks independently verified successful, historical migration rehearsal skipped. See [IW14 Batch F](../operations/iw14-batch-f.md) for historical limitations. Growth Intelligence premium follow-up merged via [PR #1200](https://github.com/csbrotherslabs/lumispixel/pull/1200); 9/9 owner local tests and visual approval, 7 applicable CI workflows / 10 jobs independently verified, including PostgreSQL 18, SQLite, Chromium, concurrency and scale; [CI acceptance evidence](https://github.com/csbrotherslabs/lumispixel/pull/1200#issuecomment-7836372901). Full dark mode deferred until after client product addition. |
| IW15 | [PR #1201](https://github.com/csbrotherslabs/lumispixel/pull/1201) confirmed merged. Final accepted head `58164731051890d9238db560733751b85bc3badb`, 12 successful checks, one inapplicable legacy PR1175 rehearsal skipped. [Final Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50279108386) independently verified PostgreSQL 18 (job retains historical 16 name), SQLite, Chromium, IW14/IW15 concurrency, migration and scale steps. See [IW15 Batch G](../operations/iw15-batch-g.md) for historical evidence and limitations. No production activation. |
| IW16 | [PR #1202](https://github.com/csbrotherslabs/lumispixel/pull/1202) merged into dev; accepted head `db8d855312033cbf90a4e4838e4986d4ed003e31`. [Final CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50415995187) PostgreSQL 18, SQLite, Chromium, integration/security, races, synthetic scale and full regression passed; seven successful workflows / ten successful jobs verified, branch-specific PR1175 rehearsal skipped, IW12 baseline comparison step skipped (verify applicability). Historical failures and corrections remain in [Batch G](../operations/iw16-batch-g.md). No production certification. |
| IW17 | [Batch A](../operations/iw17-batch-a.md) owner-reported 46/46 and 69/69 passing, migration drift none; local SHA/backend unprovided. Batch B [local evidence reviewed](../operations/iw17-batch-b.md): owner reported 13/13 focused (2.267s), submitted PostgreSQL benchmark confirmed 1/1 (56.839s), all 56 scenario-scale records / 1,120 warm requests, all existing budgets pass and zero growth across 28 scenarios, five cursor journeys pass. Local SHA unprovided. Observation priorities AI/email/employee and approval pagination carried to C; no speculative optimization. Dependency/staging reviews and final CI remain open. Owner approved C; [Batch C](../operations/iw17-batch-c.md) implemented bounded loopback HTTP + report-admission profiles and capacity evidence; six pure tests pass, PostgreSQL smoke and owner review pending. |
| Merge/deployment | No IW17 merge into dev, discretionary CI, production deployment, scheduling, external delivery or live workflow activation authorized. |

## Resume IW17
Read [Batch C](../operations/iw17-batch-c.md), [Batch B](../operations/iw17-batch-b.md), [Batch A](../operations/iw17-batch-a.md) and engineering protocol. Verify current feature HEAD; C source implemented, owner local smoke and concurrency evidence pending. Review workload envelope and remaining staging requirements before D. Preserve historical security, performance and recovery gates. Final CI remains frozen until authorized acceptance.

## Milestone update format
Replace rolling snapshot at meaningful milestones; preserve detailed history in
canonical story records. Record date, scope/non-goals, verified base/branch/
candidate/PR, contracts, exact checks and results/caveats, unresolved risks,
approval, merge and deployment separately. Never include sensitive data or logs.

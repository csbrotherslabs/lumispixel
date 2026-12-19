# Current engineering status and handover

Last verified: 2026-12-19. Rolling snapshot; verify live refs and PRs before work.

| Item | Verified state |
| --- | --- |
| dev baseline | `40711a6d2886ab4fb658991c3f8b49bd5fa1fd7e`, verified IW17 merge via PR #1203 |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197); historical evidence in [IW13 Batch E](../operations/iw13-batch-e.md) and PR handover |
| IW14 | Merged via [PR #1199](https://github.com/csbrotherslabs/lumispixel/pull/1199), accepted PR head `ecf517c44af35941366e61eae19bf6e6018c69cf`; 34 targeted local tests owner-reported passing, 12 CI checks independently verified successful, historical migration rehearsal skipped. See [IW14 Batch F](../operations/iw14-batch-f.md) for historical limitations. Growth Intelligence premium follow-up merged via [PR #1200](https://github.com/csbrotherslabs/lumispixel/pull/1200); 9/9 owner local tests and visual approval, 7 applicable CI workflows / 10 jobs independently verified, including PostgreSQL 18, SQLite, Chromium, concurrency and scale; [CI acceptance evidence](https://github.com/csbrotherslabs/lumispixel/pull/1200#issuecomment-7836372901). Full dark mode deferred until after client product addition. |
| IW15 | [PR #1201](https://github.com/csbrotherslabs/lumispixel/pull/1201) confirmed merged. Final accepted head `58164731051890d9238db560733751b85bc3badb`, 12 successful checks, one inapplicable legacy PR1175 rehearsal skipped. [Final Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50279108386) independently verified PostgreSQL 18 (job retains historical 16 name), SQLite, Chromium, IW14/IW15 concurrency, migration and scale steps. See [IW15 Batch G](../operations/iw15-batch-g.md) for historical evidence and limitations. No production activation. |
| IW16 | [PR #1202](https://github.com/csbrotherslabs/lumispixel/pull/1202) merged into dev; accepted head `db8d855312033cbf90a4e4838e4986d4ed003e31`. [Final CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50415995187) PostgreSQL 18, SQLite, Chromium, integration/security, races, synthetic scale and full regression passed; seven successful workflows / ten successful jobs verified, branch-specific PR1175 rehearsal skipped, IW12 baseline comparison step skipped (verify applicability). Historical failures and corrections remain in [Batch G](../operations/iw16-batch-g.md). No production certification. |
| IW17 | [PR #1203](https://github.com/csbrotherslabs/lumispixel/pull/1203) merged; accepted head `8ae14452b5e713fbea721b34d5ebda6d2bc62458`. Seven workflows independently confirmed successful; PR1175 migration rehearsal skipped by branch condition. Historical A–F evidence and remaining gates in [Batch G](../operations/iw17-batch-g.md). Two-user local and short endurance passed; 12-user latency unqualified; synthetic recovery and local collector evidence passed, provider/staging and installed dependency advisory evidence open. No production certification. |
| IW18 | Owner approved A repository deliverables and B; [Batch B](../operations/iw18-batch-b.md): trusted scratch resolved Python scans 44 base/86 visual zero reported advisories (not installed inventory); identical Worker lock high advisory GHSA-37g9-w4hg-h9qr remediated by wrangler 4.171.0, ws 8.23.1; npm post-scan zero, 15/15 Worker tests after scratch Django signing setup. Source login throttle process-local and proxy trust unverified; proposed B.1 correction pending approval. Effective branch protection, actual deployment/staging, installed dependency and edge controls remain mandatory release gates. No CI or deployment. |
| Merge/deployment | IW17 merged by owner authorization; no IW18 merge, deployment, discretionary CI or production activation authorized. |

## Resume IW18
Read [Batch B](../operations/iw18-batch-b.md), [Batch A](../operations/iw18-batch-a.md), [IW17 G](../operations/iw17-batch-g.md). Owner approved A repository deliverables and B. Review advisory remediation and approve targeted shared authentication throttle/ingress correction B.1; installed dependency and staging/provider evidence remain blocked. Preserve all gates; discretionary CI frozen until authorized G.

## Milestone update format
Replace rolling snapshot at meaningful milestones; preserve detailed history in
canonical story records. Record date, scope/non-goals, verified base/branch/
candidate/PR, contracts, exact checks and results/caveats, unresolved risks,
approval, merge and deployment separately. Never include sensitive data or logs.

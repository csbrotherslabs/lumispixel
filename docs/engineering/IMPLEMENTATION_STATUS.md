# Current engineering status and handover

Last verified: 2026-12-18. Rolling snapshot; verify live refs and PRs before work.

| Item | Verified state |
| --- | --- |
| dev baseline | `2e8c14dd9b8757fa2ed4da36346d4a94a691b847`, verified IW15 merge via PR #1201 |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197); historical evidence in [IW13 Batch E](../operations/iw13-batch-e.md) and PR handover |
| IW14 | Merged via [PR #1199](https://github.com/csbrotherslabs/lumispixel/pull/1199), accepted PR head `ecf517c44af35941366e61eae19bf6e6018c69cf`; 34 targeted local tests owner-reported passing, 12 CI checks independently verified successful, historical migration rehearsal skipped. See [IW14 Batch F](../operations/iw14-batch-f.md) for historical limitations. Growth Intelligence premium follow-up merged via [PR #1200](https://github.com/csbrotherslabs/lumispixel/pull/1200); 9/9 owner local tests and visual approval, 7 applicable CI workflows / 10 jobs independently verified, including PostgreSQL 18, SQLite, Chromium, concurrency and scale; [CI acceptance evidence](https://github.com/csbrotherslabs/lumispixel/pull/1200#issuecomment-7836372901). Full dark mode deferred until after client product addition. |
| IW15 | [PR #1201](https://github.com/csbrotherslabs/lumispixel/pull/1201) confirmed merged. Final accepted head `58164731051890d9238db560733751b85bc3badb`, 12 successful checks, one inapplicable legacy PR1175 rehearsal skipped. [Final Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50279108386) independently verified PostgreSQL 18 (job retains historical 16 name), SQLite, Chromium, IW14/IW15 concurrency, migration and scale steps. See [IW15 Batch G](../operations/iw15-batch-g.md) for historical evidence and limitations. No production activation. |
| IW16 | Owner approved [discovery](../operations/iw16-discovery.md) and [Batch A](../operations/iw16-batch-a.md). Corrected navigation targeted owner retest 23/23 in 27.884s; exact local SHA/backend not supplied. Owner directed [Batch B](../operations/iw16-batch-b.md): bounded scoped Command Center priorities, assignment/own-request filter, source links and alert deduplication implemented; static and isolated projection helper validation passed, owner reported 48/48 targeted local tests passing, 33.978s; exact SHA/backend not supplied. Owner authorized [Batch C](../operations/iw16-batch-c.md): restricted read-only configuration register and operator governance evidence protocol implemented; owner reported 35/35 targeted tests passing in 29.779s (exact local SHA/backend not supplied). Owner authorized [Batch D](../operations/iw16-batch-d.md): ambiguous execution quarantine, safe recovery and broker-outage regression tests; continuity evidence/runbook integration documented. owner reported 83/83 targeted tests passing in 72.789s (exact SHA/backend not supplied). Owner authorized [Batch E](../operations/iw16-batch-e.md): shared Command Center hero and responsive navigation, priority/governance layout, sidebar active-module reveal and scoped accessibility/theme refinement. Owner reported 55/55 functional tests passing (49.478s); browser run failed 21 assertions across dark-theme controls/heading/badges and shared desktop navigation. Scoped canonical color and compact rail corrections implemented; owner reported unchanged browser retest 2/2 passing (51.439s), exact local SHA/backend not supplied. Owner authorized [Batch F](../operations/iw16-batch-f.md): conflicting unfinished attempts quarantined, priority access evidence corrected, targeted handoff regression, explicit PostgreSQL races/scale and CI gate definitions added. Static checks and isolated ORM helper checks passed; full repository local validation and measured benchmark/lock evidence pending. No PR or CI authorization. |
| Merge/deployment | IW16 must not merge into dev without separate explicit approval. No production deployment, scheduling, tracking, external deliveries or workflow activation authorized. |

## Resume IW16
Read the discovery, Batch A–F and engineering protocol. Verify live dev and feature
HEAD; review targeted local results and measured synthetic budgets, address failures
without weakening gates, and request Batch G/final CI approval. Maintain discretionary CI freeze and all domain
security/financial/privacy contracts. Historical details remain in canonical
milestone documents and PR evidence, not blanket production certification.

## Milestone update format
Replace rolling snapshot at meaningful milestones; preserve detailed history in
canonical story records. Record date, scope/non-goals, verified base/branch/
candidate/PR, contracts, exact checks and results/caveats, unresolved risks,
approval, merge and deployment separately. Never include sensitive data or logs.

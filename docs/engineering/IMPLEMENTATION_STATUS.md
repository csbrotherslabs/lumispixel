# Current engineering status and handover

Last verified: 2026-12-18. Rolling snapshot; verify live refs and PRs before work.

| Item | Verified state |
| --- | --- |
| dev baseline | `2e8c14dd9b8757fa2ed4da36346d4a94a691b847`, verified IW15 merge via PR #1201 |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197); historical evidence in [IW13 Batch E](../operations/iw13-batch-e.md) and PR handover |
| IW14 | Merged via [PR #1199](https://github.com/csbrotherslabs/lumispixel/pull/1199), accepted PR head `ecf517c44af35941366e61eae19bf6e6018c69cf`; 34 targeted local tests owner-reported passing, 12 CI checks independently verified successful, historical migration rehearsal skipped. See [IW14 Batch F](../operations/iw14-batch-f.md) for historical limitations. Growth Intelligence premium follow-up merged via [PR #1200](https://github.com/csbrotherslabs/lumispixel/pull/1200); 9/9 owner local tests and visual approval, 7 applicable CI workflows / 10 jobs independently verified, including PostgreSQL 18, SQLite, Chromium, concurrency and scale; [CI acceptance evidence](https://github.com/csbrotherslabs/lumispixel/pull/1200#issuecomment-7836372901). Full dark mode deferred until after client product addition. |
| IW15 | [PR #1201](https://github.com/csbrotherslabs/lumispixel/pull/1201) confirmed merged. Final accepted head `58164731051890d9238db560733751b85bc3badb`, 12 successful checks, one inapplicable legacy PR1175 rehearsal skipped. [Final Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50279108386) independently verified PostgreSQL 18 (job retains historical 16 name), SQLite, Chromium, IW14/IW15 concurrency, migration and scale steps. See [IW15 Batch G](../operations/iw15-batch-g.md) for historical evidence and limitations. No production activation. |
| IW16 | [Discovery](../operations/iw16-discovery.md), [A–F and E.1/E.2 records](README.md#canonical-document-routing) implemented; owner reported final browser 3/3 passing (62.194s), E.2 governance 26/26 (49.696s), F functional 53/53 (45.572s), PostgreSQL race retest 2/2 (9.064s) and scale 1/1 (31.718s). Exact local SHA/version and benchmark/screenshot evidence not supplied. Feature entry verified at `0c6d252613f7f0f4a8905dff301f5f26291f2e0e`, 13 commits ahead of dev, zero behind. Owner authorized [Batch G](../operations/iw16-batch-g.md) and final required CI; acceptance pending exact-head evidence. PR [#1202](https://github.com/csbrotherslabs/lumispixel/pull/1202) initial head `aa1afaa` failed IW14 Chromium overview alignment (1.15625px vs 1px); required CI contract failed. Source review found separate geometry samples despite common fixed grid row. Corrected test measurement to same-frame actual geometry after fonts, retained original thresholds and added top-edge assertion/diagnostics. Candidate `efe84b80` passed all Chromium steps (Django CI 50388347778), but PostgreSQL and SQLite each failed the same IW4 native-form literal textarea assertion; required CI contract failed. Replaced the stale row-count/attribute-order assertion with scoped HTML semantic checks retaining native POST, CSRF, required controls, label association, limits and submit; no runtime or workflow changes. Isolated semantic checks 12/12 and Python compilation passed; full Django unavailable in scratch. Candidate `17f235c` passed targeted IW16 PostgreSQL/SQLite, recovery races, scale and Chromium; full 2399-test suites on both backends failed the same two obsolete Command Center copy assertions, so required CI failed. Corrected legacy tests to assert authorized module links, role identity, actual activity/audit evidence, administrator-only governance access and denial, with no runtime change. Added the class to both existing focused IW16 CI steps; full suites remain required. Python/YAML and supplied rendered-evidence checks passed; fresh exact-head CI pending. No merge or production activation. |
| Merge/deployment | IW16 must not merge into dev without separate explicit approval. No production deployment, scheduling, tracking, external deliveries or workflow activation authorized. |

## Resume IW16
Read [Batch G](../operations/iw16-batch-g.md) and the engineering protocol.
Verify live dev, PR and exact feature HEAD; collect required CI results, measured
synthetic budgets, screenshots and applicable skip reasons. Correct failures
without weakening existing gates. Record the final acceptance decision; separate
explicit approval required for merge and production activation.

## Milestone update format
Replace rolling snapshot at meaningful milestones; preserve detailed history in
canonical story records. Record date, scope/non-goals, verified base/branch/
candidate/PR, contracts, exact checks and results/caveats, unresolved risks,
approval, merge and deployment separately. Never include sensitive data or logs.

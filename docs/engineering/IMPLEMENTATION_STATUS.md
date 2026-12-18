# Current engineering status and handover

Last verified: 2026-12-18. Rolling snapshot; verify live refs and PRs before work.

| Item | Verified state |
| --- | --- |
| dev baseline | `f7610027c83d65d122117fdb97f4808f7cba8574`, verified IW14 merge commit |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197); historical evidence in [IW13 Batch E](../operations/iw13-batch-e.md) and PR handover |
| IW14 | Merged via [PR #1199](https://github.com/csbrotherslabs/lumispixel/pull/1199), accepted PR head `ecf517c44af35941366e61eae19bf6e6018c69cf`; 34 targeted local tests owner-reported passing, 12 CI checks independently verified successful, historical migration rehearsal skipped. See [IW14 Batch F](../operations/iw14-batch-f.md) for historical limitations. |
| IW15 | Owner approved discovery by directing Batch A. [Discovery](../operations/iw15-discovery.md) and [Batch A](../operations/iw15-batch-a.md), feature/iw15-enterprise-reporting-center. Owner-reported A 34/34 targeted tests passed (14.864s); exact local SHA and system/migration output not supplied. Owner approved [Batch B](../operations/iw15-batch-b.md); executive/growth reports, comparative history and latest-only segmentation implemented; owner-reported B 58/58 tests passed (42.290s). [Batch C](../operations/iw15-batch-c.md) authorized and implemented (ten financial/infrastructure previews, shared facade); owner-reported C 88/88 tests passed (47.582s). [Batch D](../operations/iw15-batch-d.md) authorized and implemented; 32 report previews, five governance reports preview-only. Owner-reported D 124/124 tests passed (51.405s). [Batch E](../operations/iw15-batch-e.md) authorized and implemented; private artifacts, bounded real renderers, isolated generation/schedules/owner notices and locmem-only email handoff. Owner-reported E 87/87 tests passed (26.870s); exact local SHA/system/migration output not supplied. [Batch F](../operations/iw15-batch-f.md) authorized and implemented; capability-gated Reporting Center shell, 32 authorized definitions, read-only previews outside isolated validation, isolated owner-scoped execution, schedules and attempt history. F static/presentation smoke passed; owner rejected visual experience after recording review. Owner approved IW15.7.1 consolidated refinement; semantic contrast, compact controls, scoped canvas chart, catalog, KPI/table/lineage and empty states corrected; synthetic presentation, chart draw and static template fixtures passed. Owner subsequently reported 25/25 functional tests passed (6.782s), browser report 30 heading-color subtest failures; directed IW15.7.2 card/row alignment refinement. Balanced responsive grids, card-backed headings/controls, stronger diagnostic contrast and alignment assertions implemented; static template checks passed. Owner then reported 31 browser failures; authorized IW15.7.3. Actual branch CSS reproduced the dark-heading defect in local Chromium: public heading all-property 500ms transition delays color while dark surfaces change immediately. Scoped reporting heading transition removed; existing alignment and browser assertions preserved, additional transition assertion; 180 real Chromium synthetic fixture theme/view/width/motion checks passed, minimum contrast 15.7243:1. Owner reported full browser acceptance 1/1 passed (17.867s) and explicitly approved [Batch G](../operations/iw15-batch-g.md). G implements fenced publication re-observation/reauthorization, a shrinking-cohort export regression, explicit PostgreSQL races and migration rehearsal, synthetic scale gates and no-skip CI coverage. Static compile, workflow preservation and six publication double checks passed; owner reported all six local runs passing (78 tests × 3; 3 concurrency/migration, 1 scale, 1 browser inferred from counts/sequence; 239 executions, 183.452s). Exact local SHA/backend, benchmark metrics, system/migration drift outputs and visual artifacts not supplied; final exact-candidate CI acceptance remains pending authorization. No PR opened. |
| Merge/deployment | IW14 merged into dev. IW15 not merged; no production deployment, scheduling, tracking or external delivery activation authorized/verified. |

## Resume IW15

Read [discovery](../operations/iw15-discovery.md), [Batch A](../operations/iw15-batch-a.md), [Batch B](../operations/iw15-batch-b.md), [Batch C](../operations/iw15-batch-c.md), [Batch D](../operations/iw15-batch-d.md), [Batch E](../operations/iw15-batch-e.md), [Batch F](../operations/iw15-batch-f.md),
[Batch G](../operations/iw15-batch-g.md), [engineering protocol](DEVELOPMENT_PROTOCOL.md) and [index](README.md). Verify
candidate SHA, review reported G local evidence and obtain owner authorization for final CI. Preserve
CI freeze, source access, explicit unavailable data, cohort privacy, money
accuracy and no production activation. Existing historical story records and
PRs retain prior milestone evidence; no blanket release certification.

## Milestone update format

Replace rolling snapshot at meaningful milestones; preserve detailed history in
canonical story records. Record date, scope/non-goals, verified base/branch/
candidate/PR, contracts, exact checks and results/caveats, unresolved risks,
approval, merge and deployment separately. Never include sensitive data or logs.

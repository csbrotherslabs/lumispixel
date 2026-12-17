# Current engineering status and handover

Last verified: 2026-12-17. Rolling status snapshot, not an automatic GitHub mirror. Verify refs and PR state before resuming. Update at each meaningful milestone.

| Item | Verified state |
| --- | --- |
| dev baseline | `cf1060bc7c92f55e4dd9e84992cddcb1edb5fde2`, identical to supplied base via GitHub compare |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197), exact accepted head `9922b9303ca85c45ccecdf63c946ecbf702de762`; [final acceptance/merge handover](https://github.com/csbrotherslabs/lumispixel/pull/1197#issuecomment-7817126349) records all 13 applicable checks successful, historical conditional exclusions and five-width Chromium acceptance; workflow-run metadata corroborates successful applicable workflows and skipped historical rehearsal. No independent visual inspection certified. |
| IW14 | Owner approved [discovery and architecture](../operations/iw14-discovery.md); [Batch A foundation](../operations/iw14-batch-a.md) implemented on `feature/iw14-business-growth-intelligence`, owner-reported SQLite 27/27 and PostgreSQL concurrency 1/1 passing. [Batch B journey and activation](../operations/iw14-batch-b.md) implemented; owner-reported SQLite 17/17 and PostgreSQL concurrency 1/1 passing. [Batch C retention, health and marketplace](../operations/iw14-batch-c.md) implemented; targeted runtime validation pending. No PR opened. |
| Merge/deployment | IW13 merged into dev, production deployment not authorized or verified. IW14 unmerged; no production change, tracking, experiment or outreach activation. |

## Resume IW14

Read [IW14 discovery](../operations/iw14-discovery.md), [engineering protocol](DEVELOPMENT_PROTOCOL.md) and [index](README.md). Discovery approved; Batch A implemented, see [Batch A](../operations/iw14-batch-a.md) for exact scope and validation commands. Reuse IW5 registry/snapshots/aggregation, IW6 customer identity and segmentation, IW9 authoritative finance/subscription evidence, IW12 automation and IW13 governance. Preserve existing permissions and unavailable states; paid revenue/paid churn remain unavailable without verified provider evidence. Static syntax checked; owner reported 28 passing targeted test executions (11.730 seconds total); exact local SHA and separate system check/migration-drift output not supplied. Performance benchmark and final acceptance remain pending. No production DB inspection or CI run initiated. Owner approved Batch B; targeted source and metric implementation committed on same branch. Owner reported Batch B SQLite 17/17 passing (6.339 seconds) and PostgreSQL concurrency 1/1 passing (3.888 seconds); exact local SHA and separate system check/migration-drift output not supplied. Owner approved Batch C; retained-source retention and inactivity, IW6 onboarding review and marketplace provenance collectors implemented. Targeted local runtime tests pending; await owner review before Batch D. Preserve CI freeze, required checks and no merge without authorization.

For IW13 detailed historical evidence, consult [Batch A](../operations/iw13-batch-a.md), [Batch B](../operations/iw13-batch-b.md), [Batch C](../operations/iw13-batch-c.md), [Batch D](../operations/iw13-batch-d.md), [Batch E](../operations/iw13-batch-e.md) and the final PR handover (supersedes pending snapshots). No automated enforcement, disposal or expansion of governance authority. Earlier acceptance exceptions remain scoped to their candidate and environment.

## Milestone update format

Replace the rolling snapshot at meaningful milestones; detailed history belongs in the canonical story record. Record date, authorized scope/non-goals, verified base/branch/candidate/PR, implementation and contracts, exact checks and evidence (including caveats/skips), unresolved risks, approval required, and merge/deployment status separately. Never record customer data, secrets, unsanitized logs or credentials.

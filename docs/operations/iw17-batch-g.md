# IW17 Batch G — Enterprise acceptance and IW18 handover

2026-12-18. Owner authorized G and remaining acceptance work. Runtime candidate 170c4e44756f3807477f4bafc88b55ca20d67059; verified dev baseline 597c5a004863c7c5b145f2a07c244c3d92b4cec7. No merge or deployment authorization.

## Consolidated evidence

Read [A](iw17-batch-a.md), [B](iw17-batch-b.md), [C](iw17-batch-c.md), [D](iw17-batch-d.md), [E](iw17-batch-e.md), [F](iw17-batch-f.md) for historical contracts and evidence. Owner reported 45/45 targeted presentation/domain regressions (11.861s), pip check: No broken requirements found. Prior conversation review reported after-contrast 1/1 OK (78.481s), four stages, zero unexpected outcomes, admission uniqueness and cleanup; raw log not independently reverified in this checkpoint. Exact local SHA not supplied. Do not infer a latency pass. Earlier matched contrast demonstrates throughput benefit but not full tail remediation. No further speculative runtime tuning.

| Gate | Disposition |
|---|---|
| Security and access | Prior A–F local evidence; final exact-candidate CI pending |
| Performance | Two-user local qualification and 120s endurance passed; 12-user Command/Reporting budgets remain unqualified; representative multiprocess staging required |
| Recovery | Synthetic PostgreSQL dump/restore and replay passed; actual provider backup/PITR and rollback drill pending |
| Observability | Local signed collector and retry tests passed; independent host, external alert/dead-man and provider telemetry pending |
| Dependencies | pip check passed; advisory scan of exact installed environment outstanding, not a clean security verdict |
| Integration/browser | Final mandatory CI pending |
| Production | Not certified or authorized |

## IW18 release gates

Before production activation: verify actual worker/pool topology and connection headroom; measure representative HTTP concurrency with unchanged 400/500ms budgets and sufficient samples; verify edge/media authorization and expiry; run trusted dependency advisory scan recording versions, date and advisory IDs, remediate applicable findings; demonstrate provider backup restoration and measured RPO/RTO, worker failover and rollback; prove independent monitoring and alert receipt/expiry; review deployment configuration and owner signoff. No risk waiver implied by handover. Keep final CI evidence tied to exact PR head and record skipped checks with applicability. Do not merge without owner approval.

## Current decision

G evidence consolidation initiated; acceptance remains open pending mandatory CI and unresolved security/performance evidence. This is an engineering self-review, not independent third-party certification. No additional local benchmark repetition requested.

## Owner authorization

Owner explicitly approved Batch F and authorized final CI. Discretionary CI freeze lifted for mandatory IW17 acceptance only. Residual gates above remain open; no merge or production authorization. This documentation-only commit requests final PR workflows without a skip-CI marker.

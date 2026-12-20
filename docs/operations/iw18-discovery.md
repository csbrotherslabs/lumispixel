# IW18.1 — Production readiness discovery and architecture assessment

2026-12-19 — documentation-only; owner approval pending. Verified dev 40711a6d2886ab4fb658991c3f8b49bd5fa1fd7e, IW17 PR #1203 merged; feature/iw18-production-readiness-operational-handover created from exact SHA. Exact PR head 8ae14452b5e713fbea721b34d5ebda6d2bc62458 had seven successful workflows (Django, Production Readiness, Media Worker, Email Architecture, P2 Reliability, P2 Email Notification, Semantic integration), one skipped historical rehearsal. Reviewed [IW17 G](iw17-batch-g.md), F, engineering index/status/protocol and deployment/monitoring runbooks. Historical owner-local evidence is not rerun or reclassified; historical IW1–IW16 records remain authoritative within scope. Unrelated open PRs untouched. No PR opened, no CI requested. Listed workflows do not trigger on feature-only push. No deployment or runtime work.

## Architecture and current limitations
Retain Gunicorn/Django behind the existing HTTPS edge/reverse proxy; PostgreSQL canonical data, Redis TLS broker, Celery workers and single Beat, private B2 signed media via Cloudflare and isolated public-media route; independent collector, alert and dead-man outside app failure domain. See [Gunicorn](../../gunicorn.conf.py), [systemd](../../deploy/systemd/), [Redis](redis-cloud-celery.md), [B2](../../B2_USER_UPLOADS.md), [health](../deployment-health-checks.md), [database audit](../database-connection-audit.md), [monitoring](iw11-independent-monitoring.md), [backup](../database-backup-restore.md), [rollback](deployment-rollback-incident-recovery.md). Defaults up to four gthread/web workers x two threads; sample Celery concurrency one. Actual deployed SHA, resource quotas, topology, effective settings, pool/direct/worker/vector connection limits and restart overlap remain unknown; do not infer production capacity. Preserve private/public and dev/prod separation, dependency-free liveness, DB/broker readiness, separate media/email/worker monitoring. No speculative tuning, new infrastructure or design changes.

## Readiness matrix
| Gate | Evidence today | Required closure | Batch |
|---|---|---|---|
| Dependency advisories | pip check passed owner-reported; no vulnerability scan | Trusted current advisory scan of exact installed Python and relevant worker/JS deps, versions/date/advisories; remediate applicable high/critical | B |
| Security/tenant/privilege | Historical domain and CI | Verify auth, sessions, tenant isolation, secret lifecycle, headers, CSRF/CORS/rate/webhook, privacy and audit; denied regressions and deployed controls | B/F |
| Signed edge/media | Historical contract CI | Isolated synthetic valid/expired/altered/unauthorized/wrong-environment requests, cache and private origin controls | B |
| HTTP capacity | Two-user local 120s endurance qualified; 12-user Command/Reporting p95 unqualified (earlier F 898.31/1101.33ms vs 400/500ms) | Representative Linux multiprocess HTTP using same budgets, adequate samples and multiple load levels, sustained load and correct outcomes | C |
| DB/worker/queue | Local connection reuse improved throughput but not full tail | Actual topology/headroom, pool/direct and restart overlap, CPU/memory/network/DB waits, no connection exhaustion, lost or duplicate work | C |
| Provider DR | Synthetic PostgreSQL restore passed, no provider proof | Verify backup/PITR, isolated restoration and integrity, measured RPO/RTO against owner-approved targets | D |
| Migration/rollback | PR1175 branch-specific skip; existing migration CI | Deployed SHA/schema and prerequisites, isolated actual-to-candidate upgrade and schema-compatible rollback rehearsal | D/G |
| Monitoring | Signed local collector and retry tests, no external proof | Separate failure domain, actual alert receipt, dead-man expiry/recovery, provider telemetry | E |
| Continuity | IW1–IW17 historical acceptance | Integrated domain, photographer/client, responsive/theme/accessibility critical-path checks | F |
| Release governance | IW17 CI passed; dev metadata reports not protected | Verify effective rulesets and required checks, exact candidate/head/base, authorized final CI and owner go/no-go | A/G |
| Handover | Existing canonical runbooks | Operational owners, escalation, support cadence, residual risks, program closure | H |

Historical workflow explicitly gates on feat/photographer-website-publishing (PR1175); skip is expected by branch condition, not evidence of deployed-schema compatibility. Establish current deployed SHA and migration graph, rehearse current-to-candidate on an isolated target. Never fake or alter live migrations.

## Proposed execution roadmap and acceptance
- A: complete release governance, inventory, risk reconciliation, migration applicability, acceptance matrix. Exit: owner approves plan and target environment; any unavailable evidence stays open.
- B: exact dependency advisory inventory (including Python and relevant JS), privilege/session/tenant, secrets, edge/media, rate/headers/CSRF/CORS/webhook, audit/privacy. Exit: no unresolved applicable high/critical issues; denied-case regressions and applicable effective controls pass.
- C: production-like Linux multiprocess HTTP, fixed datasets/workload, 1/2/4/8/12-user and sustained profiles, DB pool/connections and wait categories, queue admission/recovery, resource utilization. Exit: unchanged budgets (400/500ms Command/Reporting p95 and all other existing thresholds), sufficient samples, supported measured capacity, no unexpected outcomes/headroom stop or state regressions. No production capacity extrapolation.
- D: provider backup/PITR and isolated restore, measured RPO/RTO, worker failure/replay, storage consistency, migration and rollback. Exit: integrity and measured recovery/rollback evidence.
- E: independent collector host/provider signals, alert delivery and dead-man expiry and recovery, operational thresholds, escalation and cadence. Exit: isolated failure/recovery evidence including monitoring host loss.
- F: integrated permission-scoped IW1–IW17 business flows and unchanged photographer/client workflows, responsive/theme/accessibility, security and recovery regression. Exit: all applicable contractual gates pass, no unnecessary redesign or full dark mode.
- G: exact integrated RC, final mandatory CI only on explicit authorization, migration/preflight/smoke/rollback plan and formal go/no-go. No merge/deploy automatically.
- H: evidence-linked runbooks, ownership/escalation, support cadence, residual risk and next product handover. Distinguish implemented, validated, merged and deployed.

Severity proposal: critical (data loss/exposure, unsafe access, loss of recoverability); high (material security/integrity/availability or required performance/recovery failure); medium/low limited degradation or nonblocking polish. Unresolved critical/high and missing mandatory evidence block go decision. Medium/low require impact, mitigation, owner and due date. Store candidate SHA, environment, sample size, timestamp, expectations, result and evidence link. Synthetic local is not staging/production proof. Preserve all thresholds/security; no discretionary CI during freeze.

## Minimum owner-assisted requirements by batch
A/C/D: sanitized deployed SHA/migration status, actual service count/topology and resource quotas, pool and provider connection limits, identify isolated staging target and approve load ceiling before load testing.
B: exact installed environment advisory scan where unavailable; sanitized versions and advisory IDs; staging media/edge access stays local.
D: authorized provider restore to isolated target, timestamps, verifier and integrity results, backup/PITR and approved RPO/RTO targets; never live destructive recovery.
E: separate monitoring failure domain confirmation and external alert/heartbeat receipt, expiry and recovery timestamps; no secret/webhook disclosure.
G: owner final CI authorization; separate merge/deploy authorization. Staging/provider access not established, do not mark missing evidence successful. Request only new necessary evidence as each batch begins. No runtime changes or tests performed at discovery.

## Owner decision
Owner approved IW18.1 discovery and proposed architecture and authorized Batch A on the existing branch. See [Batch A release governance](iw18-batch-a.md) for current disposition and required owner evidence. No CI, merge or production authorization.

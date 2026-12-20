# LumisPixel engineering knowledge base

Start with [AGENTS.md](../../AGENTS.md). Read this short routing index and
the [current status and handover](IMPLEMENTATION_STATUS.md) on each new story.
Read the [development protocol](DEVELOPMENT_PROTOCOL.md) for execution and
acceptance rules. Then follow only the links relevant to the change.

GitHub is the version-controlled source of truth for engineering decisions,
contracts and milestone evidence. Chat summaries are useful handovers, not
authoritative technical specifications. Verify live branch and PR state and
check implementation/tests for the exact candidate. Historical documents retain
their original scope, limitations, measurements and release decisions; do not
interpret them as current production certification.

## Canonical document routing

| Area | Existing sources (retain in place) |
| --- | --- |
| Runtime architecture and local setup | [Repository README](../../README.md), [apps](../../apps/), [config](../../config/), [deployment configuration](../../deploy/) |
| Media, upload isolation and delivery | [Gallery storage in README](../../README.md#gallery-media-storage), [B2 user uploads](../../B2_USER_UPLOADS.md), [Cloudflare implementation](../../cloudflare/) |
| Workspace UI | [Workspace design system](../design/workspace-design-system.md), [canonical page standard](../design/workspace-page-standard.md), [internal Command Center visual standard](../design/internal-workspace-theme.md) |
| Public UI | [Public premium design system](../design/public-premium-design-system.md), [legacy design system](../design/design-system.md), [components](../design/components.md), [accessibility audit](../public-homepage-accessibility-audit.md) |
| Access, scope and audit | [IW1–IW2 handoff](../operations/IW1-IW2_HANDOFF.md), [IW4 handoff](../operations/IW4_HANDOFF.md), [IW6 authorization/privacy](../operations/IW6_04_AUTHORIZATION_PRIVACY.md), [IW6 handoff](../operations/IW6_HANDOFF.md), [IW7 handoff](../operations/IW7_HANDOFF.md), [IW8 acceptance](../operations/IW8_FINAL_ACCEPTANCE.md) |
| Metrics, identity and finance | [IW5 release](../operations/IW5_12_RELEASE_HANDOFF.md), [IW6 data contracts](../operations/IW6_DATA_CONTRACTS.md), [IW9 acceptance](../operations/IW9_14.md) |
| Resource operations and AI credits | [IW10 resource foundation](../operations/iw10-resource-foundation.md), [AI credit governance](../operations/iw10-ai-credit-governance.md), [storage operations](../operations/iw10-storage-operations.md), [infrastructure economics](../operations/iw10-infrastructure-economics.md), [other operations documents](../operations/) |
| Monitoring and incident reliability | [IW11 release readiness](../operations/iw11-release-readiness.md), [independent monitoring](../operations/iw11-independent-monitoring.md), [incident governance](../operations/iw11-incident-governance.md) |
| Automation, execution and email | [IW12 execution foundation](../operations/iw12-batch-a.md), [IW12 hardening and acceptance](../operations/iw12-batch-f.md), [IW12 UI alignment](../operations/iw12-17-premium-alignment.md); other IW12 batch documents in [operations](../operations/) |
| Business growth intelligence | [IW14 discovery](../operations/iw14-discovery.md), [IW14 hardening and acceptance](../operations/iw14-batch-f.md); earlier batch records in [operations](../operations/) |
| Reporting and executive intelligence | [IW15 discovery](../operations/iw15-discovery.md), [IW15 Batch A](../operations/iw15-batch-a.md), [IW15 Batch G acceptance](../operations/iw15-batch-g.md) |
| Enterprise integration | [IW16 discovery](../operations/iw16-discovery.md), [Batch A](../operations/iw16-batch-a.md), [Batch B](../operations/iw16-batch-b.md), [Batch C](../operations/iw16-batch-c.md), [Batch D](../operations/iw16-batch-d.md), [Batch E](../operations/iw16-batch-e.md), [Batch F](../operations/iw16-batch-f.md), [E.1 approval refinement](../operations/iw16-batch-e1.md), [Batch G acceptance](../operations/iw16-batch-g.md) |
| Production qualification / operational handover | [IW18 discovery](../operations/iw18-discovery.md), [Batch A release governance](../operations/iw18-batch-a.md), [Batch B security qualification](../operations/iw18-batch-b.md), [B.1 authentication ingress](../operations/iw18-batch-b1.md), [Batch C capacity qualification](../operations/iw18-batch-c.md), [Batch D disaster recovery](../operations/iw18-batch-d.md), [Batch E observability](../operations/iw18-batch-e.md), [Batch F continuity](../operations/iw18-batch-f.md), [Batch G acceptance and handover](../operations/iw18-batch-g.md), [Batch H production release](../operations/iw18-batch-h.md), [IW17 final handover](../operations/iw17-batch-g.md) |
| Independent enterprise security / readiness | [IW17 Batch A](../operations/iw17-batch-a.md), [Batch B](../operations/iw17-batch-b.md), [Batch C](../operations/iw17-batch-c.md), [Batch D](../operations/iw17-batch-d.md), [Batch E](../operations/iw17-batch-e.md), [Batch F](../operations/iw17-batch-f.md) |
| Performance and scale | [Performance gate](../performance-ci-gate.md), [IP performance evidence](../performance/), [IW3 handoff](../operations/IW3_HANDOFF.md), [database connection audit](../database-connection-audit.md) |
| Testing and CI | [README test gate](../../README.md#tests-and-pull-request-gate), [browser E2E](../browser-e2e-ci.md), [reliability gate](../reliability-ci-gate.md), [actual workflows](../../.github/workflows/) and the applicable story acceptance record |
| Deployment and recovery | [Deployment health](../deployment-health-checks.md), [database backup/restore](../database-backup-restore.md), [rollback and incident recovery](../operations/deployment-rollback-incident-recovery.md), [backup recovery](../operations/backup-restore-recovery.md), [Celery/Redis](../operations/redis-cloud-celery.md) |

## Security and contract preservation

Do not treat this index as a new authorization specification. Follow the current
domain policies and regression tests, including fresh actor and server-side
authorization, capability and record/field scope, tenant isolation, privacy
allowlists, audited governed mutations, private media access, and safe recovery.
Retain relevant permissions even when changing UI or optimizing queries.
Never add secrets, real customer data, raw sensitive diagnostics, private URLs
or production credentials to the documentation (including commits, logs and PRs).

When a domain evolves, update its canonical record or add a narrowly scoped
versioned decision/acceptance record and link it here only if it provides a new
reusable reference. Do not copy seven existing documents into seven generic
duplicates. If conflicting guidance or an unverified design is discovered,
record it as an open question and obtain approval before changing a contract.


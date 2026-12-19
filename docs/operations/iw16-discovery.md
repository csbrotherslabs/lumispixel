# IW16.1 — Enterprise workspace integration discovery
2026-12-18. Owner approved discovery and Batch A. Verified dev
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`, IW15 [PR #1201](https://github.com/csbrotherslabs/lumispixel/pull/1201),
accepted PR head `58164731051890d9238db560733751b85bc3badb`: 12 successful checks,
one inapplicable branch-specific PR1175 historical rehearsal skipped. Final
[Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50279108386)
passed IW14/IW15 SQLite, PostgreSQL 18, Chromium, concurrency, migration and
synthetic-scale steps. No production activation certification.

## Scope and decisions
The IW1/2 and IW5 handoffs anticipate later integration and release gates;
no standalone approved IW16 roadmap located. Owner approved the proposed A–G
integration milestone. Reuse IW1–15 domain services, data models, scoped
authorization, approvals, audit, snapshot registry, notification visibility,
exceptions, worker recovery, reporting and shared shell. No duplicate task,
notification, approval, incident, metric engine or warehouse. Preserve existing
dark/light design; deferred platform-wide dark mode redesign stays deferred.

A: explicit navigation registry, sidebar/Command Center parity, contextual
handoffs. B: authorized operational attention projection using existing domain
ownership and assignments. C: integrated access, separation of duties, audit,
retention and activation governance. D: continuity, recovery and runbooks.
E: targeted consistent premium accessible UI, no gratuitous redesign. F:
security, concurrency, integrity, bounded query/performance and regression.
G: exact-candidate required CI, integrated acceptance, readiness and risk
register. Separate approval for each batch, final CI, merge and production
activation. Historical IW17/IW18 independent and production-like validation
and rollout requirements are not waived.

## Priority gaps and acceptance
Separate sidebar and shortcut definitions, permissive missing-key fallback,
missing trust/safety and infrastructure shortcuts and incomplete detail active
location are source-confirmed. Existing customer/support/approval links,
record scopes, domain attention, recovery and notification services should be
extended only where necessary. Operational readiness requires separate proof
of real backup restoration, rollback exercises, provider/configuration and
retention/privacy review; no live data inspected. Dev reports unprotected,
repository rulesets empty at discovery; review separately, no config mutation.

Preserve all existing security and performance contracts. No unauthorized
record disclosure or mutation, no bypass of independent role/record/source
checks, no duplicate effects, failure/retry and audit coverage. Initial new
synthetic targets: Command Center p95 <=400ms and <=15 queries, attention
selector p95 <=250ms, integrated view <=500ms, query growth <=2; measure
baseline and retain existing domain budgets. Use disposable PostgreSQL and
SQLite, Chromium 320/390/768/1024/1440 and both supported themes, protected
migration and reliability gates. Synthetic evidence is not production capacity.
No discretionary CI until separately authorized, no merge or production changes.

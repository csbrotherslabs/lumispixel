# Engineering efficiency and acceptance protocol

Goal: deliver production-quality software with minimum necessary discovery,
computation, CI and rework. The owner-approved efficiency rules do not waive
any existing security, correctness, performance, test or release contract.

## 1. Story entry and targeted discovery

- Verify the repository, branch, HEAD and intended base, and check for existing
  work (including related PRs). Use a dedicated branch from verified dev for a
  new story; continue the authorized feature branch for its approved batches.
  Do not rebase, force-push, reset, mix unrelated changes or merge without
  authorization. Do not disrupt another active feature branch.
- Read root and applicable nested AGENTS.md, the engineering index, current
  status/handover, and the specific canonical contracts. Inspect the named
  modules, callers, tests and relevant diffs first. Reuse unchanged verified
  findings; expand the search only for an unexplained dependency, cross-cutting
  risk or security/architecture question. Avoid full-tree scans by default.
- Define scope, non-goals, invariant contracts, intended checks and acceptance
  criteria. Get approval for material architectural/security/business decisions,
  changed scope or meaningful milestones; avoid unnecessary approval loops.

## 2. Consolidated implementation

- Batch related subtasks into cohesive reviewable changes; preserve branch and
  batch approval boundaries. Prefer existing components, services, abstractions
  and domain contracts; remove accidental duplication, not working behavior.
- Diagnose root causes using evidence before editing. Fix shared causes once;
  do not blindly cycle through changes or rerun unaffected expensive checks.
- Preserve tenant/data isolation, permission enforcement, exact metric semantics,
  money/ledger integrity, idempotency, audit, migration and rollback safety,
  bounded queries, error states, responsive accessible premium presentation.
  Use real persisted data and distinguish unavailable from zero.
- Use the least intensive reasoning/model appropriate to the task: ordinary
  discussion/requirements/log triage with lightweight reasoning; standard
  implementation, tests and UI fixes with moderate effort; intensive reasoning
  for complex architecture, security/privacy, concurrency, data integrity or
  difficult debugging. Escalate only when justified. This is a workflow choice,
  not a guarantee of AI quota savings or a model-setting override.

## 3. Testing and CI

- Test locally in isolated development/test environments with synthetic data,
  never production databases, credentials, providers or live messages.
- During implementation, run the smallest relevant checks: changed-module
  tests; affected contract regressions (including denied cases for permissions);
  syntax/system checks and migration drift where applicable; targeted browser,
  query-growth, concurrency or failure-injection coverage where the risk demands
  it. Consult the exact existing commands and settings in the canonical gate
  and story documents before executing.
- Freeze discretionary remote CI until the owner-authorized final acceptance
  milestone. Do not open/update a PR or push to a triggering branch during the
  freeze if it would launch discretionary runs. Inspect workflow triggers first.
  For documentation-only work, verify links, diff and paths locally where
  possible. If a freeze-safe publication is impossible, ask before triggering CI.
- Do not disable workflows, required checks, skip required tests, relax budgets,
  change assertions just to pass, cancel another story's authorized runs, or
  bypass branch protection. Security/reliability blockers may justify requesting
  earlier CI approval.
- At final acceptance, run all required existing gates for the exact candidate
  SHA (including README prerequisites, PostgreSQL/SQLite, Chromium, migration,
  security, performance, reliability and applicable domain gates as required by
  the workflows and accepted story contract). Consolidate CI runs and use
  targeted local corrections before rerunning. No final pass on the strength of
  skipped, stale, failed, cancelled, missing or pending checks. Record actual
  evidence, environment, limitations and explicit release-specific exceptions;
  never convert an exception into a general waiver. No production deployment
  or merge into dev without separate explicit approval.

## 4. Milestone-based documentation

The implementing human or coding assistant owns these updates as part of each
meaningful batch, final acceptance, handover or approved merge. Keep one
authoritative record per topic; link rather than duplicate.

| Event | Required update |
| --- | --- |
| Discovery / approved design | Record scope, verified base, accepted decisions, impacted contracts and unresolved risks in the story record; update current status/handover. |
| Implementation batch | Update the existing story/batch record with changed modules, contract changes or preserved invariants, migration/rollout impact, exact targeted tests and results, limitations and next step; update current status/handover. |
| Architecture, security, UI or test contract change | Amend the relevant canonical source; retain rationale, compatibility and regression coverage. Update the engineering index only if routing changes. |
| Final acceptance | Record exact candidate SHA, required checks and artifact references, results/skips/failures, visual review and benchmark caveats, outstanding risks, owner decision and rollout/rollback constraints. |
| Approved merge / handover | Record actual merged SHA/PR, dev state, next feature branch or story, blockers, remaining acceptance and production status after verifying Git. |
| Routine minor edit | No new document if no reusable knowledge changes; include the relevant evidence in the existing batch record. |

Record reported results as reported, not independently executed. Do not commit
sensitive logs, credentials, production records, session tokens, private URLs,
or unnecessarily large artifacts. Link sanitized evidence, note unavailable
artifacts, and distinguish code completion, acceptance, merge and deployment.

## 5. Completion summary

Provide only the useful facts: branch/PR and exact candidate; scope and changed
files; tests actually run and their outcome; required checks still pending;
important caveats/risks; documented next step and approval needed. Keep the
current status/handover short and move lasting detail to the canonical story
record. On continuation, read the existing record rather than rebuilding the
entire history from chat.

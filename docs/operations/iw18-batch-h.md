# IW18 Batch H — Production release and controlled deployment

2026-12-20. Owner approved beginning controlled production release preparation. H.1 repository discovery only; no authorization to bypass G.4/G.5 gates, merge to main before acceptance, activate optional flags or deploy live services. No production access, credentials, or isolated staging target supplied. Staging was previously unavailable. Actual deployment must be independently verified.

## H.1 — Verified inventory and release scope

| Ref | SHA |
| --- | --- |
| dev | 28a79a0f587bc94564c77d5a84d935b48a1be0f0 |
| main | e77e22eedbf9a89bd77abe7d4ab8358222778ff1 |
| common ancestor | f949a8e06e5319034c54b61aab41fea7f18aabe2 |

PR #1204 merged to dev after 9 applicable workflows / 12 successful jobs; [exact acceptance record](https://github.com/csbrotherslabs/lumispixel/pull/1204#issuecomment-7882383996). Post-merge dev push: five completed successful workflows; Django CI [run 50594828747](https://github.com/csbrotherslabs/lumispixel/actions/runs/50594828747) in progress at observation. Neither ref proves installed host identity.

GitHub [comparison](https://github.com/csbrotherslabs/lumispixel/compare/main...dev) reports diverged, 1966 dev-only commits and 25 main-only commits. Both comparison directions returned 300 file entries; this is not an exhaustive inventory. Observed dev delta includes multiple schema/data migrations, account session security, studio assignment recovery, billing, contracts, notification/automation and media. Main comparison includes tracked env_lumisface dependency files; investigate repository hygiene and provenance without wholesale deletions. Main HEAD [PR #1163](https://github.com/csbrotherslabs/lumispixel/pull/1163) is remote semantic query inference: separate ai.query systemd service, bounded JSON vector response, production remote/development local inference, no model fallback, unchanged tenant and gallery authorization, model version and opt-ins, queue routing. Preserve these contracts and all other main-only changes; do not assume the change is missing from dev until compared by content. Review production semantic worker capacity, configuration and credentials only through sanitized operator evidence. No feature activation.

Read AGENTS.md, engineering index/status/protocol, [Batch A](iw18-batch-a.md), [Batch G](iw18-batch-g.md), [PR1175 migration readiness](pr1175-integration-readiness.md), release.sh, and workflow triggers. Connector lacks full tree comparison; local Git remote access failed certificate validation; no TLS bypass. No full checkout, conflict resolution, or runtime tests executed. Branch feature/iw18-production-release is from verified dev; docs only pending full ancestry integration.

## CI routing risk

Django CI, required CI contract, media contracts, operational gate and semantic integration on dev currently specify PR targets dev/feat/photographer-website-publishing and dev pushes, not main. PR1163 documentation states semantic main-target CI was added then; reconcile the differences rather than discarding required checks. Email architecture runs on PR and main/dev push; path-gated email/selfie workflows differ. Production media deploy is workflow_dispatch-only and currently requires dev; do not dispatch it. A green main PR alone is not sufficient. Qualify the reconciled release through required existing dev-target PR gates, then verify exact integrated tree and current main identity; require exact release PR acceptance, including applicable main-target gate enforcement under separate owner-approved change if necessary. Do not weaken triggers or required checks. No CI dispatch or PR during discovery.

## H.2 — Next evidence (non-production local checkout)

From an existing trusted local clone with no pending release changes, run read-only comparisons (fetch updates local remote-tracking refs; merge-tree writes only local Git objects, not the index/worktree):

```text
git fetch origin main dev
git rev-parse origin/main origin/dev
git merge-base origin/main origin/dev
git rev-list --left-right --count origin/main...origin/dev
git log --oneline origin/dev..origin/main
git diff --stat origin/main...origin/dev
git diff --stat origin/dev...origin/main
git merge-tree --write-tree --name-only origin/dev origin/main
```

Report SHAs, counts, main-only commit subjects and conflict paths/status only; do not paste patches, secrets, environment files or customer data. A merge-tree exit 1 means conflicts, not a successful candidate. Inspect full file change lists locally, including all migrations, dependencies and workflows. Use ancestry-preserving integration into the release branch after reviewing conflict semantics; no direct dev/main mutation, force push or automatic ours/theirs resolution. Exact integrated candidate tests and migration plan are pending. If refs moved, repeat scope review. Confirm actual production web/AI/worker/Beat checkout SHA(s) and clean tracked state (git rev-parse HEAD, git status --porcelain --untracked-files=no, report only clean yes/no), without pull, restart, configuration dump, or writes. Confirm availability of approved isolated Linux staging (DB/vector, Redis, media, email sink, synthetic data). No staging resources provisioned without approval.

## H.3–H.9 — Release gates and sequencing

Reuse A.5 and G.4/G.5 as binding gate authority: effective branch protection, real deployment inventory/namespace isolation, exact installed dependency and advisory inventory, trusted ingress/shared Redis, signed media, actual multiprocess capacity and 12-user breach remediation, provider database backup/PITR tested restore and objectives, queue/media recovery, actual-source upgrade and compatible rollback, independent monitoring/receipt/expiry and named on-call/backup. No waiver. Exact candidate CI and supplemental F routes required; verify full integrated scope and main-only regressions. Actual migration plan must compare deployed migrations, including PR1175 irreversible transformations if applicable; fresh CI migration does not substitute. Follow release.sh and recovery runbooks on an approved isolated rehearsal first; no live backup content in tests. Owner explicitly approves exact release SHA, maintenance window, operator, rollback compatibility and remaining gate closure before main merge and separately confirms deployment/activation. Verify production smoke, workers/Beat, queues, tenant integrity, media, auth, booking/financial flows and independent alerts before reopening. Halt on integrity or readiness failures. No production release or deploy until gates pass.

Decision: H.1 repository discovery partial, H.2 blocked pending full comparison/merge-tree and environment evidence. Production remains NO-GO. No tests run in this documentation-only checkpoint; no feature behavior changed.


## H.2 checkpoint — owner-assisted merge-tree and prepared resolutions (2026-12-20)

Owner supplied local Git Bash diffstat and merge-tree output (partial transcript starts at tail of dev diff; exact local SHA lines not included). Dev delta: 1589 changed files, 121556 insertions / 7558 deletions; main delta: 908 changed files, 399 insertions / 230942 deletions, dominated by removal of tracked env_lumisface dependencies (not an instruction to delete any operator's actual environment). Local merge-tree `1fd1f30b5b8da49488a90ef176677e16226eb2bb` reports three content conflicts: semantic-search-integration.yml, .gitignore, semantic_api.py. This tree is conflicted and must not be committed or treated as a clean candidate. Other files (including settings and client semantic tests) auto-merged at this preview, but this is not semantic verification.

Prepared reviewed conflict resolutions in release branch before ancestry merge:
- Semantic workflow: union dev/main/publishing PR targets, keep PG18 and all dev tests, retain main query inference and routing tests. No other workflow trigger changes.
- .gitignore: union local Python env exclusions and dev Cloudflare/local evidence rules. Main's deletion of tracked env_lumisface tree must survive the ancestry merge; use a separate worktree to protect the actual local environment.
- semantic_api: dev authorization, studio checks, locked gallery update, owner recheck and photographer/gallery filters retained; main JSON validated 512-vector and parameterized ::vector path used for owner/client queries; no NumPy or pgvector adapter import on web path, keep final owner consent recheck before returning. The remote inference module and task routing come from main on the actual ancestry merge; this preparatory branch is not runnable as a release until then. No production behavior activation.

Scratch Python AST parse, five static semantic invariants, YAML parse and three workflow invariants pass (both SQL bindings cast; both inputs validated; no local adapter; owner/tenant checks; all three targets, PG18 and main tests). No full checkout, Django application or integration tests run in connector. Owner must fetch exact release branch and main, create clean independent worktree, merge main with --no-commit --no-ff, validate unmerged paths are only expected files and restore three explicitly reviewed files from pre-merge HEAD; inspect staged diff and main-specific settings, service/task routing/test files and tracked env removal. Do not resolve any new conflicts generically. Run focused query/routing/semantic/auth tests and required CI guard locally; actual full CI remains frozen. Record exact integrated SHA and verify both parents before any remote release PR. No main or dev change, no deployment. All release gates unchanged.

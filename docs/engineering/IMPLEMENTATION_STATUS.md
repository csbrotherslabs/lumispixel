# Current engineering status and handover

Last verified: 2026-12-17. This is a rolling status snapshot, not an automatic
GitHub mirror. Verify branch refs and PR state before resuming any story.
Update this file at each meaningful batch/acceptance/merge; keep detailed evidence
in the corresponding operations documents and PRs.

## Current snapshot

| Item | Verified state at initialization |
| --- | --- |
| dev baseline | `84766d7a37dd0a7eb8ce164896009f851dd2911b` — IW12 merged in [PR #1196](https://github.com/csbrotherslabs/lumispixel/pull/1196) |
| IW13 | [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197), `feature/iw13-trust-safety-compliance`, observed candidate `7bd70de8b75155c5ff659fd21416875b00d9cdc2` |
| IW13 stage | Batches A–C implemented and owner-approved for CI validation per PR description. PR open; not merged. CI outcome not certified in this snapshot. No automatic enforcement or production change authorized. |
| Documentation framework | Separate documentation-only branch from the verified dev baseline. Owner approval required before integration. No change to IW13 or dev. |

## Resume IW13

On the IW13 branch, read the existing `docs/operations/iw13-batch-a.md`,
`iw13-batch-b.md` and `iw13-batch-c.md` (not present on the dev baseline).
Read the PR's latest review and authorized CI results on the exact current
candidate. Do not rerun already-authorized CI solely for this documentation
framework. Address actual failures with targeted checks, retain all security
contracts and obtain explicit merge approval. Any subsequent docs integration
must avoid overwriting IW13 records or active changes.

For prior stories, consult the [engineering index](README.md) and
[operations records](../operations/). Historical acceptance notes and
release-specific exceptions remain scoped to their candidate and environment.

## Milestone update format

Replace the rolling snapshot when a meaningful milestone changes; put detailed
history in the existing story record. Record:

- Date, story/batch, authorized scope and non-goals.
- Verified base, branch, candidate SHA, and PR (if opened).
- Implementation state, affected domains and changed contracts (or none).
- Exact checks run, environment, outcome, evidence links, skips and caveats.
- Remaining acceptance, risks, blocked/next action and owner approval status.
- Merge and deployment status separately; never infer deployment from a merge.

Do not put customer data, secrets, unsanitized logs or credentials here.

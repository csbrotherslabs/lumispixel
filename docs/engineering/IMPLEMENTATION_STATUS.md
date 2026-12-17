# Current engineering status and handover

Last verified: 2026-12-17. This is a rolling status snapshot, not an automatic
GitHub mirror. Verify branch refs and PR state before resuming any story.
Update this file at each meaningful batch/acceptance/merge; keep detailed evidence
in the corresponding operations documents and PRs.

| Item | Verified state |
| --- | --- |
| dev baseline | Original IW13 base `84766d7a37dd0a7eb8ce164896009f851dd2911b` (IW12 merged in [PR #1196](https://github.com/csbrotherslabs/lumispixel/pull/1196)); verified dev `5abc6534aa708432a2a892031a373b42a89d5e7f` integrated into the feature candidate for documentation reconciliation |
| IW13 | [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197), `feature/iw13-trust-safety-compliance`; Batch E implementation verified at `5736080db3c878cf122c17322f8952325143067d` |
| IW13 stage | A–E approved by owner for final CI acceptance. CI validated the previous A–C candidate; local E evidence and browser limitation in [Batch E](../operations/iw13-batch-e.md). First final candidate `8550db85db78dc562f560c497d2fb0e7149a15bf` blocked by Chromium alignment/label assertions; scoped correction and screenshot evidence added. Focused SQLite workspace suite passed 7/7; corrected exact-candidate CI and visual review pending. |
| Merge/deployment | IW13 remains unmerged; no production change authorized. |

## Resume IW13

Read [Batch A](../operations/iw13-batch-a.md), [Batch B](../operations/iw13-batch-b.md),
[Batch C](../operations/iw13-batch-c.md), [Batch D](../operations/iw13-batch-d.md) and [Batch E](../operations/iw13-batch-e.md)
as relevant. Follow the [engineering protocol](DEVELOPMENT_PROTOCOL.md). Next
milestone: complete the corrected exact-candidate CI acceptance.
Preserve all prior gates, Batch D PostgreSQL acceptance and Batch E Chromium
acceptance. Local Chromium executable unavailable; visual acceptance pending. No automated enforcement, data disposal, production
mutation, deployment or merge into dev without separate approval. The rolling
handover is reconciled with dev's documentation-only changes on this feature branch.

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

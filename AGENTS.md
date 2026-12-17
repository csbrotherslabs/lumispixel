# LumisPixel engineering instructions

This is the repository-wide entry point for humans and coding assistants. Read it
at the beginning of each story; it applies to all LumisPixel development.
Follow applicable nested AGENTS.md and feature-specific contracts as well.

## Start here

1. Verify the intended repository, target branch, current HEAD, active PR and
   working-tree state before changing anything. Do not reset or overwrite active
   work. For new stories, branch from verified dev unless explicitly directed
   otherwise.
2. Read the [engineering index](docs/engineering/README.md) and
   [current status and handover](docs/engineering/IMPLEMENTATION_STATUS.md).
   Re-check live Git/PR state; status entries are dated snapshots, not proof
   that a branch is unchanged.
3. Apply the [development protocol](docs/engineering/DEVELOPMENT_PROTOCOL.md).
   Open only the relevant canonical contracts, code, callers and tests.
4. Preserve existing security, privacy, data integrity, financial accuracy,
   reliability, performance, accessibility and UI contracts. Never weaken
   tests, authorization or CI to achieve a pass or save usage.
5. During implementation, run targeted local checks; freeze discretionary
   remote CI until the authorized acceptance milestone. Required gates remain
   mandatory before merge. No merge, deployment or production mutation without
   explicit owner authorization for that action.
6. Update the relevant canonical documentation and the status/handover at each
   meaningful batch or milestone. Report changed files, exact checks run,
   evidence, caveats and the next decision concisely.

## Authenticated workspace implementation rules

For authenticated workspace work, treat `docs/design/workspace-design-system.md` as the canonical specification.

- Inspect existing `lp-` components and patterns before adding markup, CSS, JavaScript, selectors, or services.
- Reuse templates in `templates/photographer_workspace/components/` and `--lp-*` design tokens; avoid one-off CSS and inline presentation.
- Preserve studio/workspace queryset isolation and server-side permission controls. Presentation must never reveal unauthorized values.
- Use real persisted data. Never ship fabricated production metrics, trends, activity, dates, or placeholder records.
- Implement applicable loading, empty, error, disabled, and permission states.
- Test narrow and wide responsive layouts, keyboard operation, focus visibility, names, landmarks, headings, and reduced motion.
- In completion reports, list changed files and the exact checks/tests run.

Do not weaken broader repository instructions or replace feature-specific conventions in a more deeply nested `AGENTS.md`.

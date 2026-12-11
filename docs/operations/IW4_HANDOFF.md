# IW4 — Internal Workspace modernization

Status: phase initialized; implementation scope and acceptance criteria to be confirmed against the approved roadmap before code changes. Dedicated draft pull request from dev. Starting dev merge commit: `0072cc760a1caa7d90ecd852c6fecaa1517ae1cf` (IW1–IW3, PR #1187).

## Carry-forward conditions

- IW3 owner-approved development acceptance: 560 local tests passed; remote synthetic server mean 3037.50 → 373.03 ms (87.72% reduction); query ceilings 13/13; p95 11/13. Dashboard (423.30 vs 400 ms) and billing (801.29 vs 800 ms) are accepted development exceptions, not strict passes. See [IW3 handoff](IW3_HANDOFF.md).
- Preserve IW2 security and privacy invariants, scoped access, audit controls, and outstanding release conditions.
- Keep production pool client connection age at zero until infrastructure/concurrency validation and separate release authorization. No production deployment or migration authorized.
- Use targeted phase-specific functional, security, and regression tests; consolidate comprehensive performance acceptance at major milestones. Do not claim runtime tests until evidence exists.
- Preserve benchmark evidence locally. No new database infrastructure or full IW3 rerun required merely to initialize IW4.

## Implementation

Not started. This branch contains only the phase handoff until IW4 scope is established. Record design decisions, changed files, test evidence, and remaining release conditions here as implementation proceeds.

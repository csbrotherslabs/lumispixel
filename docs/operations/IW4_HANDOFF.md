# IW4 — Internal Workspace modernization

Status: IW4.1 shared shell foundation implemented; local runtime and visual acceptance pending. Dedicated draft pull request from dev. Starting dev merge commit: `0072cc760a1caa7d90ecd852c6fecaa1517ae1cf` (IW1–IW3, PR #1187).

## Carry-forward conditions

- IW3 owner-approved development acceptance: 560 local tests passed; remote synthetic server mean 3037.50 → 373.03 ms (87.72% reduction); query ceilings 13/13; p95 11/13. Dashboard (423.30 vs 400 ms) and billing (801.29 vs 800 ms) are accepted development exceptions, not strict passes. See [IW3 handoff](IW3_HANDOFF.md).
- Preserve IW2 security and privacy invariants, scoped access, audit controls, and outstanding release conditions.
- Keep production pool client connection age at zero until infrastructure/concurrency validation and separate release authorization. No production deployment or migration authorized.
- Use targeted phase-specific functional, security, and regression tests; consolidate comprehensive performance acceptance at major milestones. Do not claim runtime tests until evidence exists.
- Preserve benchmark evidence locally. No new database infrastructure or full IW3 rerun required merely to initialize IW4.

## Implementation

IW4 scope: Internal Workspace shell and design modernization. Incremental adoption of the canonical workspace design system, preserving existing access policy, routes, data, query budgets, and feature-specific styling until each module is migrated.

### IW4.1 — shared shell foundation

- Load shared workspace tokens before internal CSS. Use the standard wide container and responsive gutters; improve topbar spacing and navigation control targets.
- Add skip link, landmark target, active-section state and accessible collapsed navigation names. Replace fake Reports link with an explicitly unavailable placeholder.
- Mobile drawer now manages focus, background inert state, Escape, tab wrapping, breakpoint transitions and opener restoration; desktop collapse preference tolerates unavailable browser storage. Keep existing account navigation and capability checks.
- Add template regression test. No models, migrations, views, backend permissions, or query selectors changed. No local Django/Chromium tests executed by connector.

Run focused tests: `python manage.py test apps.internal_ops.tests_sidebar --settings=config.settings_test --noinput`. Manually verify desktop expanded/collapsed, 768/390/320px widths, keyboard skip link, mobile drawer open/close/Escape/Tab, account disclosure, and restricted employee navigation before acceptance. Later increments cover shared page header and components, module page adoption, and consolidated visual/accessibility validation. No production release or merge authorized.

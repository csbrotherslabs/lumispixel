# IW4 — Internal Workspace modernization

Status: IW4.1–IW4.9 implemented; IW4.10 consolidated acceptance pending. Dedicated draft pull request from dev. Starting dev merge commit: `0072cc760a1caa7d90ecd852c6fecaa1517ae1cf` (IW1–IW3, PR #1187).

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

### IW4.2–IW4.5 — navigation, headers, KPIs and data controls

- IW4.2: unify sidebar active states, account cluster styling and topbar typography using existing tokens; move skip link before navigation and keep it out of the mobile modal focus path. Existing capabilities, URLs, unread counts and account actions unchanged.
- IW4.3: shared header variants across all 13 main routes and nine detail/form templates; retained original headings, action slots, forms and permission conditions. Dark list/creation heroes and light detail headers. Existing feature styles remain for compatibility.
- IW4.4: shared metric grid and canonical KPI include adopted for 28 simple KPI cards. Conditional, unit-bearing and actionable cards retain their original markup/data with shared presentation. No new metrics or fabricated figures. Remaining complex card components can migrate incrementally in IW4.6–IW4.7.
- IW4.5: 15 existing tables get accessible labels, scoped column headings and keyboard-scrollable regions; 11 GET filter forms use responsive wrapping and accessible control names. Both keyset and offset pagination retain original links/filter semantics. POST behavior, URL names and backend query logic unchanged. No new database calls or migrations introduced.
- Added three focused shell regression tests for all 13 main routes, customer search/table/KPI presentation and keyset link preservation. Static source transformation checked for expected table counts and header presence; JS parsed successfully. No Django/browser runtime tests executed here. Run the existing focused shell suite with config.settings_test, then consolidate visual/accessibility and regression testing after IW4.6–IW4.9. Check 1440/1024/768/390/320px, expanded/collapsed sidebar, keyboard navigation, long data values, filters, table overflow and both pagination types. No merge or production deployment authorized.

### IW4.6–IW4.9 — controls, layouts, responsive and accessibility implementation

Owner reported IW4.1–IW4.5 focused shell suite **7/7 passed (6.622 seconds)**. That evidence applies to pre-IW4.6 commit `6485dd390f2da579f8ff47f7f6e135e7aa15c4aa`.

- IW4.6: canonical button classes with scoped token-based compatibility styles for existing controls; uniform form fields, required/error/disabled states, semantic status chip styling and contextual empty states. Preserve native controls and submit behavior, including action names/values, CSRF, disabled customer actions, multipart uploads and reply tokens. No automatic submission or fabricated data. Existing complex badges and empty-state markup retained where changing the shared API would risk workflow or heading regressions.
- IW4.7: consistent panels, record lists, spacing, description lists and heading hierarchy across main/detail/form templates. Move System Monitor inline styles into the internal component sheet. The Command Center status label now says Access active rather than implying a measured global platform health state. Data and conditional rendering unchanged except that presentation label.
- IW4.8: bounded grid children, wrapping controls, tablet stacking, narrow-screen forms/tables, long content handling, and accessible navigation fallback if sidebar JS is unavailable. Preserve horizontal scrolling for wide tables. Actual layout measurements pending.
- IW4.9: keyboard focus states, reduced-motion behavior, message announcement, visible distinction between public replies and private notes, semantic description lists, accessible chart counts and status labels. Static transformation checks preserved form opening tags apart from class additions, hidden inputs and CSRF tags; sidebar JavaScript parsed. No WCAG conformance claim. Manual visual/contrast review still required.

### IW4.10 — consolidated acceptance instructions (not executed)

Run from activated venv after pulling current PR branch:

    python manage.py test apps.internal_ops apps.internal_ops.iw4_browser_acceptance apps.internal_ops.support_browser_acceptance --settings=config.settings_test --noinput

The suite covers internal domain/security/query-budget regressions, the three additional focused shell tests, new IW4 Chromium acceptance (17 routes at desktop and mobile, representative 1024/768/320 widths, sidebar persistence, skip link, account disclosure, mobile focus trap/restoration, local table scroll, no-JS fallback), and existing HC6 support lifecycle browser acceptance. Playwright and installed Chromium required; skipped browser gates are not accepted. Tests use isolated test settings and synthetic data; no remote benchmark setup required. Browser tests block external origins in the new suite and avoid report generation. Review customer/employee/ticket detail, approvals, automation and email populated/empty/error states visually; inspect readability, contrast, and keyboard focus on actual rendered pages. Test limited employee roles with existing scope tests. Recheck production release conditions from IW2/IW3; no deployment, migration, merge, or production configuration changes authorized. Remaining full-scale and production latency/concurrency work remains outside IW4.

### IW4.10 — first consolidated run (2026-12-11)

Owner supplied local output: 203 tests in 362.314 seconds; one failure, no other reported failures or errors. The failed legacy Command Center assertion expected `Workspace status`, superseded by the documented IW4.7 `Workspace access` / `Access active` wording. Update the assertion to verify the actual access indicator and its explanatory label, preserving existing module and activity assertions. No application or security changes. Focused rerun pending; retain previous full-run result as failed until the correction is validated. Browser-specific outcomes are not individually visible in the supplied summary. Manual visual/contrast acceptance remains outstanding.

### IW4.10 — owner visual corrections

Owner reported the targeted Command Center test passed (1 test, 0.914s). Combined automated evidence for the pre-visual-correction revision is 203 tests with the original one assertion failure resolved; do not claim a fresh clean full-suite run. Owner then requested canonical branding and account dropdown alignment plus Internal within the public workspace list. Use the existing public wordmark, collapsed favicon, premium account panel partial and palette. Keep the authorized Internal destination as a direct link in the shared workspace list, including internal-only users; existing can_access_internal_workspace remains the presentation gate and the internal view still independently authorizes entry. No studio-access queries added to the internal shell; its dropdown links back to the public site to access other workspaces. Existing notification scope, native disclosure and POST logout preserved. Legacy navigation outside the premium shell may still have an additional Internal shortcut. New targeted tests and visual review pending. No merge or deployment authorized.

### IW4.10 — approved dark account / workspace presentation and wordmark correction

Owner approved the dark selector concept: obsidian and warm charcoal surfaces, champagne icons and borders, burgundy selected rows, ivory text. Apply to shared workspace switcher variants (public, inline, photographer topbar, professional and recovery), public account panels, client/legacy and mobile menus, photographer and professional account dropdowns, and Internal. Retain each host's existing control positions, role-specific links and native/JS controllers; do not move separate topbar selectors into profile menus merely for visual consistency. Rebuild public_account.bundle.css exactly from its two source stylesheets; connector verified previous bundle equality and regenerated it deterministically. Internal uses the same 107:31 wordmark crop as homepage/professional navigation to remove the square source canvas's excess whitespace, at up to 176px; compact icon remains on desktop collapse.

Internal's account dropdown now includes the current workspace and a permission-checked, private/no-store GET fragment at /internal/workspace-options/ to discover existing client, studio and professional choices only when expanded. Ordinary internal page renders continue to skip studio discovery. Existing workspace-select POST authorization, CSRF and preferences unchanged; current Internal is a direct link, not a new persisted workspace enum. No-JS and network-failure fallback opens homepage; choices are discarded on collapse and reauthorized on subsequent fetch. No migrations, dependencies or provider calls. Added targeted authorization, markup, private-cache, no-eager-discovery and browser assertions. JavaScript parsed and bundle generation checked; Django/browser and visual results for this revision remain pending. Run focused navigation and existing browser acceptance before merging. No production changes authorized.

### IW4.10 — open workspace selections in a new tab

Owner requested that choosing a workspace from the dropdown opens a new browser tab. Shared option links and existing CSRF-protected workspace-select POST forms now use native target="_blank" with rel="noopener", including on-demand Internal options, the professional link, client and studio forms, and homepage fallback. Legacy Internal shortcuts follow the same rule. All selections, including the highlighted choice, open a new tab; the dropdown footer explains this. Browser settings ultimately determine tab versus window. Existing navigation preferences, server-side authorization, CSRF, and scoped studio destinations remain unchanged; no window.open or new JavaScript, backend changes, migrations, or production changes. Added focused rendered-markup regression coverage. Local runtime and browser verification pending.

### IW4.10 — remove redundant Internal navigation shortcuts

Removed the standalone LumisPixel Internal header button and duplicate account-menu link from the legacy shared navbar used by the Client Dashboard. The authorized workspace-selector option remains the only Internal entry in that navigation, including its existing separate-tab behavior. No authorization or workspace-selection logic changed. Added regression coverage for authorized employee/client and ordinary client accounts. Local test and visual verification pending.

### IW4.10 — compact premium sidebar and topbar, including mobile

Owner approved sidebar and navbar refinement after visual review. Shell-only obsidian/champagne/burgundy palette; compact desktop rows (36px minimum), tightened section spacing, subtle scrollbar, fixed sidebar header/footer with independently scrollable navigation. Simplified footer uses authorized request employee identity consistently and removes the redundant green Superuser tag. Warm ivory sticky topbar with stacked bronze workspace label and stronger page title; existing account/notification cluster retained. Mobile drawer uses 44px touch targets, dimmed overlay, safe-area padding, scrollable navigation, compact 64px minimum topbar, readable two-line context, and viewport-bounded account panel. Short landscape drawer reduces nonessential identity footprint; no-JS navigation remains available. Existing routes, controls, authorization conditions, dropdown loading and new-tab behavior preserved. Added mobile opener label synchronization and browser/markup assertions. Static JS syntax checked; local Django, actual browser layout, desktop fit, contrast and mobile visual acceptance pending. No migrations, dependencies or deployment.


### IW4.10 — final mobile refinements and owner acceptance

Completed mobile drawer shadow removal, selectively scrollable module/department collections, compact navigation rows, consistent section heading spacing and Command Center vertical rhythm. Added browser regressions and deterministic synthetic department fixtures so scroll acceptance is independent of suite order. Owner reported Django system check clean; consolidated run: 219 tests in 324.753s, one browser assertion failure (218 without reported failures/errors). After fixture/diagnostic correction at commit a4a6c3b00616ba98a5d7e1657c23a32f64c83220, owner reported targeted IW4 browser acceptance: 1 test in 26.812s, OK. No fresh full-suite run after that correction; do not represent this as a single clean 219-test run. Owner explicitly authorized merge into dev after targeted pass. No production deployment authorized; IW2/IW3 release conditions and outstanding performance validation remain applicable. No new database migrations for these refinements.

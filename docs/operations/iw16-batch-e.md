# IW16 Batch E — Premium Unified Internal Workspace Experience
2026-12-18. Owner reported Batch D 83/83 local tests in 72.789s and authorized E.
Verified feature parent `73115e11dbeacee1f9658210fea17610f7bb150d`, unchanged dev
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`, no open feature PR. No discretionary
CI, deployment, live activation or merge.

## Targeted review and implementation
Source review of shared shell, Command Center, priorities and governance
templates/styles, accessibility and workspace design standard, module access,
sidebar, executive metrics and existing IW4/IW14/IW15 browser tests. Existing
accepted domain pages retain common header/navigation and domain-specific
forms/data. Do not rebuild accepted customer, support, employee, billing, AI,
storage, automation/email, system, trust/safety, growth, reporting or
approval/audit pages. This is source-level review, not fresh platform-wide
rendered visual acceptance.

- Shared one-h1 Command Center hero and subsection topbar titles; concise
  purpose, remove redundant overview eyebrows, greeting and static Access
  active indicator. Existing sidebar role identity and department directory
  remain; all authorized metric definitions/values, timestamps and links retained.
- Active primary/unselected ghost section and scope controls, 44px targets,
  focus indication, aligned mobile scope buttons and stacked section links.
- Priority and controls registers use single column below 1200px and two on
  desktop, wrapping metadata, aligned source actions and no empty time column.
  Neutral configuration badges, explicit activation warning and labeled
  evidence sections, no inferred readiness.
- Reveal existing aria-current destination within sidebar's own scroll area,
  retaining focus trap, Escape restoration, order, URLs, no-JS fallback and
  desktop compact rail. Mobile links use 44px target. No global theme redesign;
  local warm overview text/surface compatibility and overdue label contrast.
- Optional h2 for page-level empty state on existing include; default h3
  unchanged. No fake loading state for server-rendered GET; error and
  permission behavior unchanged.

No route, service, query, model, capability, migration, scheduling, provider or
dependency changes. Preserve all financial/security/privacy contracts. Existing
module/browser acceptance remains mandatory because the shell is shared.

## Acceptance
New functional presentation test verifies common hero, one active section,
17 neutral flag states, scope-aware empty heading and executive denial.
Explicit Chromium test covers overview, both priority scopes and governance
at 320/390/768/1024/1440px in both opt-in themes: overflow and control
alignment/height, heading/status/control contrast, focus, private data
non-disclosure, active destination reveal and Escape on a later Audit route.
Optional screenshots through IW16_BROWSER_ARTIFACT_DIR.
Static checks: two Python files compile, seven template block-nesting and
three CSS brace-balance checks pass, sidebar Node syntax check. Actual
sidebar script also checked with simulated DOM geometry/focus/viewport for
active reveal, modal inert state, escape and desktop breakpoint. No Django
checkout/runtime or functioning Chromium: Chromium wrapper and Playwright
launch failed for missing executable. No actual DOM/render, screenshot,
browser or full visual accessibility certification here.

Owner local acceptance (isolated test settings):
```
python manage.py check --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw16_controls apps.internal_ops.test_iw16_priorities apps.internal_ops.test_iw16_navigation apps.internal_ops.test_module_access apps.internal_ops.tests_sidebar apps.internal_ops.test_iw5_dashboard --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw16_browser_acceptance apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput
```
Use existing Playwright Chromium; do not replace missing execution with skips.
F/G full exact-candidate acceptance remains outstanding. Next: local
functional/browser acceptance and Batch F approval.

## Owner local browser failure and correction
Owner reported 55/55 targeted functional tests passing (49.478s). The subsequent
Chromium run executed both explicit browser suites (39.004s) and reported 21
failures: 20 dark-theme width/section subtests (inactive section/scope links,
source actions, empty-state heading, neutral governance badges), plus the IW4
expanded desktop rail overflow at 1440x900. Local exact SHA/backend not supplied.
The root-computed compatibility text aliases do not follow body-scoped dark
tokens; new controls and neutral badges now explicitly resolve canonical theme
foreground/surface pairs, including hover/focus. Empty heading color updates
without transition. Desktop navigation row minimum is 32px and section gaps are
reduced; mobile 44px targets, accessible focus, ordering, active reveal and
independent overflow remain unchanged. No browser expectations weakened.
Static palette contrast: dark secondary on surface/page and primary on
surface/page exceed 4.5:1; actual rendered contrast and fit remain pending
the unchanged owner browser suites. No CI/merge/activation authorized.

## Owner acceptance — 2026-12-18
Owner reported both unchanged browser tests passed (2/2, 51.439s) after the
contrast/sidebar correction and authorized Batch F. Remote feature parent
verified at `dce6e713d4dd61a1e31ddd8d03edf79d42533de6`; exact local SHA, DB
backend and screenshot artifacts not supplied. This is owner-reported local
browser evidence, not full platform or production acceptance.

# IW7.12 — Employee workspace experience refinement

Presentation-only refinement of the employee command center, directory, profile, creation/edit forms, department and role administration, branch hierarchy, onboarding, accountability and governed access request/approval screens. Existing authorization, URLs, form fields, service behavior, audit scope and migrations are retained. The only Python presentation change sets the active employee navigation context.

Employee styles load after the canonical workspace component stylesheet and reuse its palette, typography, spacing, shape and control tokens. No global shell style changes. Shared filter grid, aligned action row, 44px controls, responsive navigation and visible keyboard focus. All table columns remain available at narrow widths; only the named table region scrolls horizontally, not the heading or pagination. Responsive cards, readable long names and codes, semantic status labels, native role capability disclosure and branch navigation. Shared explicitly labeled form fields, required markers, error summary, help text IDs, native checkbox sizing, disabled assignment fields and separate grouped form sections. Review snapshots on employee access approvals are labeled as historical, not live state; full payload and existing confirmation remain available.

No extra client-side framework or JavaScript required. No screenshots generated in the remote repository environment. Browser acceptance is local and must actually pass before declaring visual acceptance.

## One targeted browser run (Windows CMD)

Use existing local PostgreSQL test configuration and installed Playwright Chromium.

```cmd
python manage.py test apps.internal_ops.iw7_browser_acceptance --settings=config.settings_test --noinput > iw7-batch-d-browser.log 2>&1
type iw7-batch-d-browser.log
```

Two browser methods: 19 affected routes at desktop and mobile, representative dense routes at tablet and 320px; verify table scroll regions and retained columns; keyboard filter submission, drill-down, branch navigation, capability disclosure, form labels, read-only assignment fields, approval confirmation, scoped onboarding and no-JS fallback. Do not repeat the 67-test functional suite now; consolidated regression and existing CI gates are IW7.13. Manual visual review and comprehensive accessibility compliance are not claimed by these targeted checks.

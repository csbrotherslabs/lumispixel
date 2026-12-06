# MP7.13 — Final QA and release readiness

Candidate starts from 3706fccf4b9dc5ecbf4d7de5c4d58be193bd7196. Draft PR #1179 targets dev. No deployment or merge is authorized by this validation commit.

## Automated gates
1. Source inventory and architecture: python scripts/audit_email_branding.py; python scripts/check_email_architecture.py.
2. Targeted formatting, password recovery, gallery, invoice, receipt, team and support tests (P2 email notification gate). Existing lifecycle, encryption and provider tests remain required.
3. Django system checks, migration drift, static collection, full SQLite and PostgreSQL regression.
4. Explicit opt-in homepage Playwright suite, no skipped cases, and existing private gallery/workspace browser suites. Review assertions against approved mobile design; do not suppress genuine defects.

## Manual acceptance
Review all public pages at desktop and mobile widths, carousel swipe and keyboard behavior, CTA and anchor destinations, public recovery and onboarding, all identified email MIME pairs, email clients (Gmail, Outlook, Apple Mail), and approved synthetic-recipient Brevo delivery evidence. Test transport uses in-memory SMTP backend and synthetic keys; do not run tests against customer databases or send live emails.

Record failures and correct them on the feature branch; rerun relevant tests and full gates on the final candidate. Keep PR draft until final acceptance; separate authorization for merge and deployment.

## MP7.13.5.2 — Public CSS isolation

Existing lean-assets routes now load public_foundation.css and direct font/icon stylesheets instead of main.css and its transitive legacy dependencies. Existing page styles, route list, JavaScript, design tokens and authenticated navigation remain in place. Non-lean routes (including Get Started and account entry) retain the original pipeline until explicitly migrated. Font and icon payload optimization, production compression and page-specific asset trimming are separate phases.

Acceptance: rerun core and account-entry regressions, the complete opt-in browser suite (no skips), and manually compare desktop/mobile visuals and authenticated navigation. Collect fresh mobile and desktop Lighthouse reports under equivalent conditions. Source size reductions are not measured performance gains. No deployment until acceptance.

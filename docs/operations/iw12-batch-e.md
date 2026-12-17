# IW12 Batch E — Automation and Email Operations

The shared internal hero and navigation keep the existing URLs and access controls. The Automation Center separates platform jobs, workflows, findings, support failures, financial activity and trends. Use the findings queue to acknowledge, claim, verify resolution or request an eligible execution retry. Browser assignment always targets the signed-in operator. Existing JSON endpoints and transition checks remain in force.

Email Operations separates rolling delivery activity from reconciliation, exceptions and closed-day trends. Review a delivery before recording a verified outcome. The provider lookup is explicit and POST-only. Addresses, message bodies, provider IDs and raw errors stay out of the rendered pages. There is no new email resend action.

History uses the IW12 Batch D registry and existing IW5 snapshots. Missing days remain gaps. Daily values are available from the keyboard-accessible disclosure. The live delivery page retains the existing count-based search and three-attempt preview contract. Financial reconciliation and business obligation scans run only on the relevant tabs. Enterprise-scale performance remains to be measured.

Run on the isolated test database after applying the prior Batch D migrations to any local development database used for manual browsing. Batch E adds no migrations.

    python manage.py test apps.internal_ops.test_iw12_workspace apps.internal_ops.test_email_operations_gate apps.internal_ops.test_iw3_performance apps.automation.test_iw12_obligations apps.internal_ops.test_iw12_operational_intelligence --settings=config.settings_test --noinput
    python manage.py test apps.internal_ops.iw12_workspace_browser_acceptance --settings=config.settings_test --noinput

The browser acceptance module requires local Playwright Chromium. It uses synthetic data and blocks non-local requests.

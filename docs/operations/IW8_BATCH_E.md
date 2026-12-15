# IW8.13 — Premium Customer Support Experience

Module-local adoption of the LumisPixel workspace token API. Covers Command Center, All Tickets, Support Queues, Intelligence, Reply Library, SLA Policies and Ticket 360. Shared shell and public Help Center unchanged. No domain logic, permission, migration or dependency changes.

Equal-height metric grids, paired panel stretching, responsive filters, scrollable semantic directory, readable badges, explicit empty states, audience-specific conversation composers, keyboard section navigation and accessible numeric trend table.

Acceptance: run the existing browser suite at 1440/768/390/320 widths. It verifies matching KPI heights, active navigation, report table semantics, keyboard disclosure, composer visibility descriptions and the existing strict lifecycle. Manual visual review remains required; automated tests are not WCAG certification.

Windows CMD:
`python manage.py test apps.internal_ops.support_browser_acceptance --settings=config.settings_test > iw8-batch-e-browser.log 2>&1`
`python manage.py test apps.internal_ops.test_iw8_batch_a apps.internal_ops.test_iw8_batch_b apps.internal_ops.test_iw8_batch_c --settings=config.settings_test > iw8-batch-e.log 2>&1`

No production deployment or merge authorized. Previous Batch D production storage and policy decisions remain outstanding.

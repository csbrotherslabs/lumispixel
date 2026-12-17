# IW12.17 — Premium workspace alignment and simplification

This follow-up to the video review retains the shared internal hero, all existing routes, data definitions, access rules, CSRF and recovery safeguards. No migration or provider changes.

- All record filters, period selectors and recovery forms share field wrappers, 44 px border-box heights and common row-end alignment. Forms wrap and stack at narrow widths. Clear is displayed only when a non-default filter is selected.
- Overview uses stable domain/status/active/failed/overdue/additional-signal columns at sufficient container widths, and labeled compact rows otherwise. Financial execution counts are not applicable and represented with em dashes. Health names recorded affected domains; all existing evidence and health logic are retained.
- Financial metrics are grouped into four invoice/payment measures and three email measures. The grouped display retains every original metric and its unavailable state.
- Historical chart/evidence detail appears when observations exist. Empty states omit redundant legends and charts. Single-page email pagination is hidden. Sensitive diagnostic details remain excluded and uncertainty review is retained.
- The browser test includes actual filter-control geometry (44 px height; same-row bottom edges within 1 px), domain column alignment, keyboard disclosure, page overflow, and populated recovery forms.

## Verification

Isolated Django template rendering with synthetic fixtures and Chromium with the shared stylesheet stack passed at 1618, 1440, 1024, 768, 390 and 320 px. This isolated layout exercise is not the complete authenticated application or production environment. Integrated Django and Chromium suites must still pass using the existing CI gates. The previous 90-day reporting performance caveat is unchanged.

    python manage.py test apps.internal_ops.test_iw12_workspace --settings=config.settings_test --noinput
    python manage.py test apps.internal_ops.iw12_workspace_browser_acceptance --settings=config.settings_test --noinput

No merge or production deployment.

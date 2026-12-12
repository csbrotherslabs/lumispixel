# IW6.5 — Customer Operations Command Center
Implementation .1–.10, local acceptance pending. Route /internal/customers/overview/ and live cohort /internal/customers/cohort/; existing directory/detail and IW5 unchanged. Sidebar adds Customer Overview, existing Customers retained. Reuses IW6 identity predicates, fresh capability policy and existing keyset navigation; distinct versioned aggregate snapshot separate from IW5 registry because its population and publication grain differ. New migration 0014.
## Metrics and refresh
Current operational accounts C|P|M; exclusive composition, overlapping client/owner/member counts, login eligibility separate from administrative status, unknown status/business type buckets, owner workspace types and account/owner onboarding flags. Attention = distinct current pending/restricted/suspended/scheduled deletion accounts; no churn/risk inference. Email unverified aggregate + drilldown require security read. No support/financial/resource aggregates outside specialist scope. No historical engagement/acquisition channel/conversion, deleted-account or stock-growth reconstruction; retained registrations grouped by account creation for completed 7/30/90 UTC days, not net growth. Missing snapshot or invalid payload unavailable; zero only valid measured zero, stale after 1h or failed refresh. Observed timestamp and definitions visible. One grouped SQL statement (<=91 buckets), validated reconciliation; row lock serializes publication, prior good observation retained on failed refresh, no PII in payload. Explicit trusted management command `python manage.py refresh_customer_command --settings=config.settings_test` (only on intentionally isolated local development DB, not necessary for automated tests). No HTTP refresh, no Beat/task activation, no production execution. Dashboard reads one snapshot after fresh authorization, no population counts on GET. Legacy per-request counts remain for IW6.6.
## Live drilldowns
Fixed allowlist, fresh actor and customer scope, private verification cohort denied without security read, date-range for retained registrations only, bounded 50 rows signed keyset via existing window, no total queries. Live results can differ from snapshot. Legacy detail links only for profile-based customers; membership-only Customer 360 not yet available. Dedicated photographer directory/segments later. No arbitrary filter or PII in snapshot. Existing tickets and billing links respect module scopes. Cohort retrieval uses existing _facts and ordered bounded queryset; final directory search/deep pagination optimization IW6.6.
## UI
Shared internal shell, existing dark hero/red accent, responsive grid, accessible semantic sections/links/definitions and SVG with equivalent expandable table. Period selection changes trend only. No client-side chart library, no external request. Browser test pending; no claim screenshot review or production performance. 

## Local acceptance
Run in Windows CMD on the isolated test configuration:
```cmd
python -m compileall -q apps/internal_ops
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw65_customer_command apps.internal_ops.test_iw64_customer_privacy apps.internal_ops.test_iw6_identity_contracts apps.internal_ops.test_iw6_customer_identity --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.tests_customer_operations apps.internal_ops.test_capabilities apps.internal_ops.test_module_access apps.internal_ops.test_record_scope apps.internal_ops.test_data_projection apps.internal_ops.test_iw3_performance apps.internal_ops.test_audit_security apps.internal_ops.test_approval_scope apps.internal_ops.test_approval_validation --settings=config.settings_test --noinput > iw65-regression.log 2>&1
set IW6_SCALE=moderate
set IW65_SAMPLES=30
set IW65_STRICT_LATENCY=1
python manage.py test apps.internal_ops.iw65_command_scale_acceptance --settings=config.settings_test --noinput > iw65-moderate.log 2>&1
set IW6_SCALE=enterprise
python manage.py test apps.internal_ops.iw65_command_scale_acceptance --settings=config.settings_test --noinput > iw65-enterprise.log 2>&1
set IW6_SCALE=
set IW65_SAMPLES=
set IW65_STRICT_LATENCY=
python manage.py test apps.internal_ops.iw65_browser_acceptance --settings=config.settings_test --noinput > iw65-browser.log 2>&1
```
New 8 functional tests and 1 each scale/browser test. Scale uses 10k/100k profile population, 1k/10k owners, 100/1000 membership-only, one dual, prior heavy audit/gallery/ticket fixtures; 270 timed dashboard HTTP requests per scale, independent roles and periods, mean/p95 250/400ms, <=12 SQL. Refresh timed separately (not request latency), cohort smoke checks 50 rows; no claims of optimized cohort search, production refresh cost, or concurrent publication test. Browser uses existing local-only Playwright, 1440/768/390 widths, keyboard, period links, cohort and overflow. All pending execution. IW6.4 combined functional gate included in 39-test command.

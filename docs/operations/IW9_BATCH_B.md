# IW9 Batch B — billing, payments, adjustments and outstanding exceptions

## Contract
- Platform billing and photographer-managed financial activity remain isolated. No provider integration, paid checkout, platform revenue inference, refund execution or external funds movement.
- Photographer financial summary and chart use the selected/default currency, no FX. Individual records retain actual invoice currency. Period cash uses completed retained payment/refund records only, not legacy amount_paid as invented dated receipts. Outstanding is current across issue dates, not historical.
- Cash remains in amount_paid. Credit issuance is not application. New dated CreditApplication rows carry currency and amount; application consumes remaining credit, updates invoice status and adds activity in one transaction. Studio lock serializes with payments and refunds. Web application requires a submission key. Existing undated consumption is not backfilled; current legacy credit state is used for owner-facing balance only, and mismatches block new mutations and internal monetary publication.
- Member credit application requires both financial create and update privileges. Payment-status percentages use invoice counts and separate period adjustment flows from invoice stocks.
- Finance/Executive aggregate view, superuser-only bounded exception identifiers, no client PII or internal monetary mutation authority. Report suppresses monetary amounts across all currencies if any integrity check fails (deliberately conservative). Pending/failed counts are current retained records, not provider attempts. Read-only, live queries; scaling and snapshot consistency improvements are deferred to Batch C/D. IW5 historical snapshot contracts unchanged until Batch C.
- CreditApplication follows credit retention/deletion; service-level evidence, not immutable legal ledger. Direct ORM and legacy imports may bypass evidence; exceptions expose mismatches, no automated repair.

## Validation (Windows CMD; PostgreSQL local test settings)
```cmd
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw9_batch_b apps.dashboard.tests_financial apps.dashboard.tests_financial_actions apps.dashboard.tests_financial_automation apps.dashboard.tests_invoices apps.dashboard.tests_financial_bulk --settings=config.settings_test --verbosity 2 > iw9-batch-b.log 2>&1
python manage.py test apps.internal_ops.iw9_batch_b_browser_acceptance --settings=config.settings_test --verbosity 2 > iw9-batch-b-browser.log 2>&1
```

Require the PostgreSQL concurrency case to run (SQLite skip is not evidence); full suite reserved for CI/final acceptance.

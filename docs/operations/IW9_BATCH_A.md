# IW9 Batch A — financial foundation and subscriptions

Base: 55cd9f280e536ce4e74763f555fd0908b9537b1a. No checkout activation, provider integration, money movement or production deployment.

- Platform financial state uses Subscription, Plan, PlanPrice, PlanAllowance and PlanEntitlement. AI units are nonmonetary. Active subscriptions are not paid subscriptions. MRR, ARR and platform collections remain unavailable.
- Photographer financial records use ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit and existing automation evidence. No amounts are imported into platform revenue. Batch A exposes only a narrow, current, fresh IW5 issued-invoice count snapshot to Finance/Executive. Existing superuser-only snapshot APIs remain unchanged. Missing, stale, or failed refresh means unavailable.
- Platform and photographer aggregate capabilities are separate. No new monetary detail, export, adjustment, or provider execution privileges.
- Subscription transitions from service writers are captured atomically with the change. No-op selection does not add evidence. Existing subscriptions are not backfilled. Lifecycle evidence is retained with the subscription (cascade on deletion); this is service-level append-only observation, not a legally immutable ledger. Direct ORM writes are outside this evidence contract. Django Admin subscription editing/add/delete is disabled; catalog admin hardening remains for Batch D.
- Paid customer selection is fail-closed even if customer_selectable is accidentally enabled. Managed local assignment remains supported through existing approved operations and does not establish payment. Provider-associated rows cannot be locally reset; provider identifiers are not rendered.
- Existing billing route preserved. Filters, keyset directory, catalog prices, detail and observed lifecycle use shared internal components. Global counts are explicitly unfiltered. Performance baseline and premium design remain for D/E.
- Batch B: currency handling, credit consumption and payment/exception contracts. Batch C: reconciliation and expanded financial intelligence. No historical financial data invented.

Local validation (Windows CMD):
```cmd
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw9_batch_a apps.internal_ops.tests_resource_operations apps.billing.tests apps.dashboard.tests_billing_account apps.internal_ops.test_capabilities --settings=config.settings_test --verbosity 2 > iw9-batch-a.log 2>&1
python manage.py test apps.internal_ops.iw9_browser_acceptance --settings=config.settings_test --verbosity 2 > iw9-batch-a-browser.log 2>&1
```

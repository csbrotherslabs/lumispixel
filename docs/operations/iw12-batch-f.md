# IW12 Batch F — Enterprise hardening and acceptance

## Integrity

- Account verification queries use the same hyphenated UUID that producers write. Reconciliation still requires the configured cutoff, grace period and account state.
- Brevo submission and callback binding serialize on a transaction-scoped PostgreSQL advisory lock for the exact message identity after taking the delivery lock. The check uses the normal READ COMMITTED isolation level. A hash collision only serializes unrelated writers. Existing ambiguous identities remain excluded. Any future writer must use the same protocol. SQLite is for functional feedback.
- An unmatched callback can be attached only while it is still unowned. No secrets, email addresses or request bodies enter the lock identifier or test output. No automatic replay or production sends are added.
- PostgreSQL report counts aggregate evidence once per current attempt. Duplicate detection spans the entire attempt table. SQLite keeps the ORM reference. Event totals and unmatched counts share a grouped query. Backlog remains independent of the selected date range.
- Existing EMAIL_READ and management checks, audit actions, worker cutover and reconciliation defaults remain in force. No schema or production configuration changes.

## Verification

Isolated Django checks passed for a matching UUID and unrelated UUID on SQLite and PostgreSQL, the four EmailAttemptMetricsTests and a mixed report parity case on each engine. Ten two-connection callback races and ten competing first publications passed on PostgreSQL. No external provider was contacted.

Run the optional scale contract on a dedicated local PostgreSQL test database with several GB of free space. It creates synthetic records inside Django's test runner. It is intentionally excluded from routine discovery.

    python manage.py test apps.internal_ops.iw12_email_scale_acceptance --settings=config.settings_test --noinput

## Scale observations

An isolated Django 6.1.4 / PostgreSQL 19 harness used the production Django email models, JIT off and 256 MB shared buffers. It seeded 1,000,000 sent deliveries, 1,000,000 current Brevo attempts and 6,100,000 events, with one delivered recipient per message and repeated request events. The checked-in fixture was also smoke-tested at reduced volume. Times in milliseconds include ORM execution. They exclude HTTP, authorization, pagination counts, concurrent traffic and rendering.

| Days | Cohort | First 50 rows, three runs | Full email_snapshot, two runs |
| --- | ---: | --- | --- |
| 1 | 8,604 | 8.6 / 6.5 / 6.6 | 122.5 / 120.0 |
| 7 | 60,444 | 8.0 / 7.5 / 6.5 | 997.6 / 952.5 |
| 90 | 777,567 | 9.2 / 6.6 / 5.8 | 8,881.2 / 8,466.7 |

All cohorts matched the expected accepted and delivered populations. The 1-day and 7-day count dictionaries also matched the ORM reference. The 7-day plan used indexed attempt and provider lookups and an index-only event evidence scan. The 90-day aggregate is still expensive. These are individual samples on synthetic data. No production latency guarantee or percentile can be inferred. Use snapshot history for long-range interactive trends.

## Release checks

Wait for the final PR checks including PostgreSQL, SQLite regression, Chromium and readiness. Review the IW12 baseline logs and migration status before release. Drain prior workers and the scheduler before migration and worker replacement, as described in Batch A. Keep provider configuration unchanged. Stop workers before rollback and preserve evidence and the forward-only identity migration. Do not automatically retry uncertain deliveries.

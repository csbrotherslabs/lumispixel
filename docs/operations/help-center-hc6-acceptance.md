# Help Center HC6 release acceptance

This gate applies to PR #1186. It is not authorization to merge or deploy.

## Local regression

Use the feature branch and loopback PostgreSQL test database. Never run these tests with production settings or live recipients.

```cmd
git pull --ff-only origin feat/help-center-modernization
python manage.py makemigrations --check --dry-run
python manage.py test apps.core.test_help_center_v2 apps.internal_ops.tests_ticketing apps.internal_ops.tests_support_notifications apps.internal_ops.tests_ticket_attachments apps.internal_ops.tests_support_hc5 apps.internal_ops.tests_support_hc6 --settings=config.settings_test
python manage.py test apps.internal_ops.tests_governance apps.internal_ops.tests_customer_operations apps.internal_ops.test_email_operations_gate --settings=config.settings_test
```

Expected: 61 + 22 = 83 tests. Three concurrency cases require a backend with real row locks (PostgreSQL), not SQLite. No skips are acceptable for the concurrency gate.

## Private attachment cutover

Migration internal_ops 0009 changes the field storage policy, adds idempotency keys/read watermark and adds indexes. It does not physically move files. Stop support writes during the local storage cutover; take DB and file backups first.

Check the storage mode without exposing credentials:

```cmd
python manage.py shell -c "from django.conf import settings; print(settings.USER_UPLOAD_STORAGE_BACKEND)"
```

If local: run the read-only audit, resolve any missing referenced files, then explicitly copy and verify using the following commands against the intended environment:

```cmd
python manage.py migrate
python manage.py migrate_support_attachments_private
python manage.py migrate_support_attachments_private --apply
```

Only after verifying authenticated download and backup restoration, optionally run `python manage.py migrate_support_attachments_private --apply --remove-legacy`. This removes verified referenced originals, not unreferenced files. The private root must be outside the public media and static roots. Never expose private_media through Nginx or any static alias. For B2, the existing private bucket object keys are unchanged; do not run the local-only migration command. Verify the bucket is private and no public CDN/Worker route serves support attachments. Historical local copies must still be inventoried and secured.

Django debug media now rejects the historical support-attachments directory. Production Nginx bypasses Django for static media; explicitly block the legacy route in each applicable virtual host, adapting the path if MEDIA_URL is different:

```nginx
location ^~ /media/support-attachments/ {
    return 404;
}
```

Do not alias private_media. Verify configuration using nginx -t before an authorized reload. Verify anonymous and authenticated direct public-media URLs for a known legacy object return 404, including from CDN, while the owner's authenticated download returns 200. Verify an unrelated user gets 404. Check content disposition, no-store and nosniff. Signature validation is not malware scanning; never preview or execute uploaded documents inline.

## Browser acceptance

Use existing Playwright installation or install in the development virtualenv if needed:

```cmd
python -m pip install playwright
python -m playwright install chromium
python manage.py test apps.internal_ops.support_browser_acceptance --settings=config.settings_test
```

Expected: one passing live-server test, no skip. Covers 1440, 768, 390 and 320 CSS px, fixed header clearance, viewport width, keyboard category selection, attachment upload/download, staff private note/public reply, native status filter, unread indicator, resolution and reopening. Manually review actual mobile devices, focus indicator contrast, font readability, screen reader labels, file error states, and keyboard navigation of all controls. Browser automation does not establish WCAG conformance.

## Worker acceptance

```cmd
python manage.py test apps.internal_ops.support_worker_acceptance --settings=config.settings_test
```

Expected: one passing isolated memory-broker Celery worker test; verifies registered task and Beat cadence, queue event and email outbox persistence. It intentionally mocks downstream email transport dispatch. It is not a Redis or production Beat integration test.

In an authorized dev/staging environment with isolated broker and nonproduction recipients, confirm worker registration via `celery -A config inspect registered`, Beat schedule, broker connectivity and successful support reconciliation over multiple 60-second ticks. Test a failed queue event, automatic retry, exhausted failure and superuser recovery. Verify email acceptance and provider delivery outcomes separately in Email Operations. Do not inject failures or send test emails in production.

## Performance and limitations

The history query growth test compares a one-ticket cohort against 201 requests; it checks page size and query count, not latency. Validate representative production-like volumes with EXPLAIN (ANALYZE, BUFFERS) on a safe test database, measure p50/p95 response time and verify the staff aggregate and search remain acceptable. Search still uses case-insensitive substring matching, and all-time staff aggregates may become expensive at scale.

The browser now carries signed intake, reply, reopen and staff message nonces; legacy tokenless POSTs remain accepted and are not replay-deduplicated. Signed staff version tokens still apply only when supplied. Read state applies to the latest conversation page, not each historical message. Database locking/uniqueness does not guarantee storage writes roll back with DB transactions; failed uploads can leave orphan objects, requiring separate storage housekeeping. No active support recipient may leave an unassigned case visible in the support queue without a staff email. Monitor unassigned cases and configure active support staff. Existing queued messages may reflect earlier status; their links still require authorization. Private storage and file signature checks do not replace antivirus/DLP scanning.

Merge only after the operator confirms migrations, 83 regression tests, worker and browser acceptance, and storage/reverse proxy cutover plan. Production rollout requires explicit approval and an environment-specific backup/rollback plan.

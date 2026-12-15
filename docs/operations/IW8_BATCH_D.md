# IW8 Batch D — security, privacy and scalability

## Security
- `SUPPORT_REQUIRE_SIGNED_MUTATIONS` defaults to true when DEBUG is false, false in debug; test settings explicitly preserve legacy fixtures. Strict test class and browser gate force true. Production intake/reply/reopen/staff notes require actor/action-bound nonce; staff updates require a signed current version (one hour) and resolution reason on finalization. Existing claim/escalate/bulk also require versions. Previously rendered forms may need reload. Explicit false is a temporary rollback/compatibility switch, not a security recommendation.
- Customer mutations reload and lock the account before ticket changes. Staff continue using IW7 provisioning and ticket locks. Download rechecks current account/assignment, ticket path, comment relationship and audience; local open/save rejects paths resolving outside private root. New attachments validate matching ticket, audience and author. Initial attachment lists bounded to 25 (normal intake has one). Existing malformed legacy records require separate investigation.
- Support audit/version no longer copies resolution reason plaintext; version uses a freshness fingerprint (not anonymization), while new update audit metadata records only a change flag, not the fingerprint. Ticket itself retains reason. Historical audit rows are not rewritten. Diagnostics projection accepts only known coarse labels and bounded numeric studio ID. Library/queue/SLA views and assignee endpoint are no-store. Existing capability grants retained; new assignee search manager-only and ticket-scoped.
- Attachment signatures are not malware scanning. Existing HC6 local migration tool remains the verified mechanism for legacy copies; production B2 bucket ACL/CDN and Nginx legacy route verification must be done by owner before deployment. No live credentials, no destructive cleanup, no production access. Orphan reclamation needs inventory, grace period and verified backup; deferred rather than automatically deleting. Notification retries preserve durable ledger; external email delivery already queued cannot be revoked by this change.

## Performance
- Queue counts consolidated to one conditional aggregate; SLA summary consolidated to one aggregate with distinct ticket counts; backlog age buckets consolidated.
- Employee choices bounded to 50 per selected queue plus preserved selection; manager-only search returns up to 50 results. Server-side eligibility validation remains authoritative. Search needs JS for switching queues / finding additional staff.
- Migration 0022 adds six indexes for creation keyset, owner/queue recency, recorded resolutions, active due dates, completed SLA clocks and ordered pending notifications. Additive standard index creation can lock writes; schedule migration with maintenance planning for large production tables. PostgreSQL plan selection not assumed.
- Synthetic 10k-ticket regression captures actual query count and wall-clock time for four pages, asserts bounded growth, reconciles counts, exercises restricted scope. No production throughput claim. Text substring search still needs measured query plans before introducing pg_trgm or additional dependency; comment/customer numbered pagination retained for compatibility.
- Current organizational write lock serializes staff changes; no claim of improved write throughput. Existing concurrency/replay and worker acceptance retained. No new default SLA policies.

## Local acceptance (Windows CMD)
`python manage.py check --settings=config.settings_test`
`python manage.py makemigrations --check --dry-run --settings=config.settings_test`
`python manage.py test apps.internal_ops.test_iw8_batch_d apps.internal_ops.test_iw8_batch_a apps.internal_ops.test_iw8_batch_b apps.internal_ops.test_iw8_batch_c apps.internal_ops.tests_support_hc6 apps.internal_ops.tests_support_hc5 apps.internal_ops.tests_ticket_attachments apps.core.test_help_center_v2 apps.internal_ops.support_worker_acceptance --settings=config.settings_test > iw8-batch-d.log 2>&1`
`python manage.py test apps.internal_ops.support_browser_acceptance --settings=config.settings_test > iw8-batch-d-browser.log 2>&1`

No production deployment or merge authorized; all runtime evidence pending.

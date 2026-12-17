# IW13 Batch B — Security Operations & Incident Management

Approved scope: IW13.3 authentication monitoring, IW13.5 security incident management, IW13.9 gallery/media/storage security. Built on Batch A commit a8bcc159c551b4cd98e39ab8e5edb03b7e63dcae (dev base 84766d7). No PR, workflow modifications, production deployment or merge.

## Observations (IW13.3)

`IW13_SECURITY_OBSERVATIONS_ENABLED` is **off by default**, including isolated tests unless explicitly overridden. Apply migration 0034 before enabling. Seven server-owned categories observe rejected and throttled sign-in, throttled recovery requests, verification-required sign-in, privileged sign-in through the existing account login view, denied invitation/stable gallery access and mismatched private gallery recipient.

One unique observation per UTC minute and category; shared cache coalesces traffic and the database unique constraint deduplicates across workers. No addresses, email, user IDs, tokens, credentials, user agents, IP digests, URLs, gallery IDs or raw request payloads. These are **observed minute buckets**, not attempt counts, user-level surveillance, complete session inventory, or confirmed compromise. Existing login, recovery and session-generation enforcement is unchanged. Ordinary failed attempts and expired links are not classified as attacks. Best-effort capture never changes an authentication result; unavailable cache/database is logged without request data and causes missing observations, not fabricated zeros. The seven-day recent intake window is a read/promotion boundary, not data retention. A separately approved retention policy and operational monitoring are required before activation. Do not enable in production as part of this batch.

Trust & Safety investigators and verified superusers may read minimized unassigned recent observations. After intentional promotion, observations are visible only to the assigned investigator and superuser. Other departments, including Executive reviewers, cannot access incident observations. Promotion is transactional, auditable, idempotent and initially unassessed; no automatic incident creation. The existing audited employee/customer session-generation and lifecycle services remain owners of actual revocation; this batch does not observe every session, administrator sign-in route, upstream auth or provider event, identify which customer experienced an aggregate event, or apply account restrictions. Existing scoped audit references may supply authorized supporting evidence; subject-specific attribution and automated enforcement are not shipped.

## Investigation lifecycle (IW13.5)

Separate from IW11 operational reliability incidents and IW8 support cases. Existing Batch A case assignment, capability scope, fresh identity, evidence-reference authorization and approval engine remain the source of authority. Status:
- Open → investigating (assess severity and acknowledge).
- Investigating → escalated (explicit high/critical severity).
- Investigating/escalated → reviewed (matching current-revision, independently approved exact remediation proposal with digest-bound review audit).
- Investigating/escalated/reviewed → resolved (available evidence for not-substantiated, or approved review for referral).
- Resolved → closed (different verified superuser from resolver, post-incident review).

Every supported transition increments the revision and writes an audit record in the same transaction. Role revocation, stale revisions, incorrect transitions and mismatched proposals fail closed. Reviewed/resolved/closed incidents cannot be reassigned; no new remediation proposal once reviewed/resolved/closed. Severity is an investigator assessment, not proof. The two dispositions deliberately mean **not substantiated** or **referred for authorized follow-up**; reviewed proposals remain approved, never executed. Closing an investigation is not certification of containment, deletion, actual remediation or legal compliance. Future execution must reuse authorized domain commands. No arbitrary investigation narrative, raw evidence, automatic punitive action or new public HTTP routes. Dashboards and escalation automation remain future batches.

## Gallery/media safeguards (IW13.9)

Apply the canonical tenant-integrity filter to invited token gallery resolution and individual visible photo media, comment, favorite and download lookups, owner photo lookup and ZIP photo selection. Preserve neutral existing denial semantics and existing file ownership checks. Normal, original and gallery-ZIP quota accounting now cooperate on the gallery row lock. ZIP creation is outside the lock; then before releasing the archive reauthorize the token/gallery, check current download permission and expiry, verify the selected photos still qualify and recheck quota under the shared lock. The compatibility bulk helper delegates to the canonical implementation rather than maintaining a second path. No Backblaze B2, Cloudflare Worker, signature format, environment or credential changes. Existing issued signed URLs are bearer URLs until expiry; this batch does not implement immediate edge revocation or claim exhaustive coverage of concurrent policy changes or external storage operations.

## Migration and acceptance

Migration 0034 adds security observation and lifecycle fields/constraints/indexes; existing Batch A incident shells remain open/unassessed. No backfill or external side effect. Roll back only after disabling capture, preserving required evidence and assessing data loss: reversal drops the new observation and lifecycle data. Existing workflow definitions and required checks remain unchanged; all full CI, PostgreSQL 18 with pg_trgm, browser/UI, performance and provider integration gates remain pending final acceptance.

Focused SQLite command:

```bash
DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py test \
  apps.internal_ops.test_iw13_security_operations \
  apps.internal_ops.test_iw13_foundation apps.accounts.test_auth_security \
  apps.accounts.test_password_recovery apps.galleries.test_client_account_access \
  apps.galleries.test_media_delivery_contract apps.galleries.test_owner_gallery_access \
  apps.galleries.test_private_login_notice --settings=config.settings_test --verbosity 1 --noinput
```

66 passed, including 10 new tests. Django check and dry-run migration drift check passed. Explicit unmodified PostgreSQL acceptance command (isolated loopback test database):

```bash
python manage.py test apps.internal_ops.test_iw13_security_operations \
  apps.internal_ops.iw13_security_concurrency_acceptance \
  --settings=config.settings_test --verbosity 2 --noinput
```

Local PostgreSQL 16.2 rehearsal: **12/12 passed**, including the two real multi-connection concurrency checks (one incident per observation, one successful ZIP per remaining quota). As in Batch A, the local PostgreSQL distribution had no pg_trgm; the isolated runner omitted only the unmanaged search-index DDL operations from existing migrations 0015 and 0017 in memory. The tracked migrations were unchanged; the actual IW13 migrations and tests ran. This is not the full PostgreSQL 18 acceptance run. The original fixture failure from TransactionTestCase removing the seeded Free plan was corrected by explicitly restoring that plan in the test fixture. `git diff --check` and staged diff checks passed.

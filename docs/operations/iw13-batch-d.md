# IW13 Batch D — Privacy, biometric and compliance governance

Owner-approved Batch D (2026-12-17); continues feature/iw13-trust-safety-compliance,
PR #1197. Verified parent: 26584524aa27a0bee90809fdff96276f72a677e2.
Original dev baseline: 84766d7a37dd0a7eb8ce164896009f851dd2911b.
Dev advanced separately to 5abc6534aa708432a2a892031a373b42a89d5e7f for engineering
documentation. No merge into dev, deployment, provider calls or production data
changes; CI frozen pending owner authorization of final acceptance.

## Implementation and contracts

- IW13.7 privacy: authenticated verified account intake from existing owned support
  ticket or biometric deletion request. One case per source; no ticket contents,
  names, document scans, face vectors or credentials copied; case starts unassigned.
  Signed, CSRF-protected support detail POST action returns only an opaque receipt.
  This is account provenance, not proof of a person's real-world identity.
  Administrator assigns cases; scoped owners configure explicit deadline periods
  measured from original source intake (never reset by reconciliation). Overdue
  queue projection is bounded and contains only case identity, kind, state, deadline
  and revision. Independent reviewed disposition and independent closure required.
  General privacy disposition is referral, NOT proof of fulfillment, export,
  correction, restriction or erasure. Those actions retain their existing source
  permissions and require separately authorized implementation/fulfillment.
- IW13.8 biometric: native deletion POST remains authoritative, including withdrawal,
  existing photographer-scoped matching and the existing completion verification.
  Best-effort post-commit capture creates the minimized governance link without
  changing the original response; if it fails, authorized admin reconciliation
  from the durable native request is idempotent. Capture requires a verified active
  account; unverified native requests remain available in the native workflow.
  Assigned privacy staff can inspect minimized source status, unwithdrawn
  purpose-specific consent and current-policy grant, never gallery/photo/face
  identifiers. Resolution as verified scope requires native completed timestamp
  and scope attestation; no blanket deletion confirmation or vector deletion.
- IW13.10 compliance: assigned obligations, explicit deadlines, scoped evidence,
  independent review and closure; administrator-configured immutable (through
  services) retention proposals with per-data-class monotonically allocated versions
  and configurable days. Advisory cutoff and review-only retention hold; hold
  release requires a different administrator and invalidates the pending case
  revision. An active class hold also blocks another version's IW13 review.
  No automatic expiration, deletion, export, purge, storage mutation, global legal
  hold enforcement or compliance certification. No legal retention periods are
  assumed; independently approved policy/authority is needed before actual disposal.
- Preserve existing security contracts: positive domain capabilities and assigned
  record scope, fresh identity/provisioning locks, source ownership, exact typed
  approval digest/audit evidence, stale revision rejection, no approval execution,
  existing audit/notification filters and original access paths. Review-only
  governance is not a new data access or legal authority. Additive audit actions
  are matched by exact domain and target. No new general staff permissions granted.
- Migration 0036 adds nullable fields/default open intake states to existing
  records, indexes for scoped queues/deadline tracking and constraints for state,
  sources and policy version. Depends on native visual_search 0013; no destructive
  data migration, backfill, schema changes to native biometric records or automatic
  enforcement. Existing Batch A shells stay open and cannot advance without source
  intake or relevant review prerequisites.

## Acceptance

The final CI gate will run the new focused functional/concurrency suite on
PostgreSQL, require no skips and preserve its log alongside the previous IW13
acceptance artifacts. This gate is additive; existing checks remain unchanged.
Batch E should consume the scoped services and add premium accessible internal
workspace views and the signed customer intake control; do not expose direct
ORM subject/source fields or proprietary data. A real data-rights fulfillment
adapter, global legal hold and any irreversible disposition require separately
approved scope and verification; do not portray advisory states as completed.

Local validation details follow below. No remote CI is run for Batch D during the
freeze. Required CI remains pending for the new candidate.

### Targeted local evidence (synthetic records only)

- SQLite regression command (67/67, no skips before final deadline/closure
  hardening and failure-injection addition):
  `DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py test apps.internal_ops.test_iw13_governance apps.internal_ops.test_iw13_foundation apps.internal_ops.test_iw13_safety_cases apps.internal_ops.test_iw13_security_operations apps.core.test_help_center_v2 apps.core.tests_help_center --settings=config.settings_test --noinput`.
- Final changed-module SQLite command (9/9, no skips):
  `DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py test apps.internal_ops.test_iw13_governance --settings=config.settings_test --noinput`.
- Final PostgreSQL 16.2 loopback harness:
  `manage.py test apps.internal_ops.test_iw13_governance apps.internal_ops.iw13_governance_concurrency_acceptance --settings=config.settings_test --noinput`
  (11/11, no skips). Existing A/B/C concurrency modules run separately, as in
  CI, passed respectively 2/2 (domain), 2/2 (security), 1/1 (safety).
  An initial combined older concurrency run failed because an earlier
  TransactionTestCase flush removed seeded departments; isolated runs passed.
  The local pgserver build lacks pg_trgm: only old unmanaged trigrams-index
  migration operations 0015/0017 were omitted in memory in this rehearsal.
  Tracked migrations remain unchanged; full CI must run actual migrations.
- `manage.py check` and `manage.py makemigrations --check --dry-run`
  with isolated SQLite settings passed, and staged diff whitespace check passed.
- Browser acceptance, full database migration/CI, provider integrations and
  real data-rights fulfillment are not certified by these local targeted checks.
  No production credentials, live provider requests or deployment.

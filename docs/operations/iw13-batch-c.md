# IW13 Batch C — Trust & Safety Case Management

Approved scope: IW13.6. Extends Batch B commit 0a4adbb1726a7949cff51646dd48c6ce4ee8e311 on the same feature branch; dev base 84766d7. No PR, workflow changes, deployment or merge.

## Intake and routing

- Existing support intake gains a Trust & safety concern category. No parallel public form, route, automatic case creation or notification.
- Authorized Customer Support employees and verified superusers can refer an active, primary ticket from its existing detail workflow. POST requires CSRF and a current signed ticket version; a repeat with the same classification is idempotent, a conflicting classification fails. The support ticket is not closed, reassigned, or otherwise mutated by the referral.
- Referral classifications: abuse, copyright, impersonation, spam, suspected fraud, unauthorized image sharing, inappropriate content, marketplace abuse, customer safety, other. These are allegations, not findings.
- Pending minimized referral records contain a source FK, classification, actor, timestamp and optional case FK. The queue projection omits ticket identifiers, actor and case identifiers; support receives only a referral receipt. Source details remain in support. Investigators may intentionally promote a pending referral into one initial unassessed case; the ordinary case assignment and fresh identity contracts then apply.
- Assigned investigators and superusers may read minimized referral provenance. The original ticket reference is exposed only while the same actor independently has access under existing support record permissions (e.g. support manager routes the ticket to that investigator's queue and assignee using the existing support workflow). Ticket content, internal notes and files are never copied. Loss of source access hides the reference. Source deletion nulls the pointer and does not delete the case. No automatic retargeting of a referral to another ticket.

## Investigation and policy review

The investigator explicitly assesses severity and acknowledges the case, may escalate high/critical cases, links authorized evidence and uses the existing independent review engine. Review-only proposals require a current investigating/escalated case and access to at least one original source or authorized non-case audit reference. A referral receipt by itself can support a not-substantiated resolution, but cannot support positive review. Case's own audit trail cannot be used as substantive evidence; newly linked evidence increments the revision and invalidates stale approvals. Positive approval validates the requester's current source access; recording approved review and resolving a referral again validate current available evidence and matching approval/digest. Review decisions are bounded and do not disclose ticket details to Executive reviewers.

Supported transitions:
- Open → investigating (explicit severity).
- Investigating → escalated (high/critical).
- Investigating/escalated → reviewed (matching independent approved review).
- Investigating/escalated/reviewed → resolved (not substantiated or independently reviewed referral for authorized follow-up).
- Resolved → closed (different verified superuser from resolver).

Each transition is atomic with a revision increment and audit event. Reviewed/resolved/closed cases cannot be reassigned, acquire new evidence or request another approval. A lost source or missing review audit fails closed; case recovery or additional evidence for reviewed cases requires a future separately governed workflow. Source ownership, cross-case references, role changes and independent review stay governed by Batch A. Existing scope is not widened. Case audit access is limited to the reachable case; support referrers cannot see case decisions.

**Enforcement boundary:** a referral is a review-only policy decision for manual, separately authorized domain-owner follow-up. It does not establish guilt, issue a legal finding, suspend an account, delete content, revoke a signed URL, alter entitlements or execute an approval. Existing customer and gallery authorization services retain enforcement ownership; no new automatic punitive actions or unverified signal-based decisions. No notification is sent by referral or case transitions (existing remediation approval notifications are unchanged). Dedicated investigation dashboards, browser acceptance, operational release and actual enforcement integrations are outside Batch C.

## Migration and acceptance

Migration 0035 adds the support category, expanded safety classifications, lifecycle fields and checks, and one-to-one support referral records. Existing Batch A case shells default to open/unassessed. No data backfill or service side effects. Reversal discards referrals/lifecycle information and requires addressing new classifications before restoring the earlier constraint; preserve evidence and plan reversal before any deployment.

Focused local test commands (isolated database):
```bash
DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py test \
  apps.internal_ops.test_iw13_safety_cases apps.internal_ops.test_iw13_foundation \
  apps.internal_ops.test_iw13_security_operations --settings=config.settings_test --noinput

python manage.py test apps.internal_ops.test_iw13_safety_cases \
  apps.internal_ops.iw13_safety_concurrency_acceptance --settings=config.settings_test --noinput
```

The PostgreSQL acceptance module exercises actual concurrent duplicate referrals and promotions. As with earlier batches, local PostgreSQL 16.2 lacks pg_trgm, so the local test runner omits only older unmanaged search index migration DDL in 0015 and 0017 in memory. Tracked migrations are not changed; IW13 migrations run. Full PostgreSQL 18, browser, performance and provider integration acceptance remains deferred until final acceptance; no discretionary GitHub workflow runs or workflow definition modifications.

## PR 1197 corrective acceptance — 2026-12-17

Initial PR CI on `7bd70de`: full PostgreSQL and SQLite regression jobs both reported the same five failures (three stale Help Center category expectations; customer privacy history 4 vs 3 queries; Operations 360 18 vs maximum 15). The dedicated IW13 PostgreSQL acceptance gates passed 39/39 with zero skips before the full regression step.

Corrections:
- Keep the eleven SupportTicket categories, validate exact labels and the new safety radio/icon. A safety intake still creates only a normal support ticket; it cannot implicitly refer or open an investigation.
- Coalesce repeated actor reloads for customer privacy history, Operations 360 approval/audit projections and authenticated internal read-only notification chrome. Reuse only an actor loaded in the current operation/request; fallback to the original fresh scope outside that boundary. Existing strict identity requirements, per-domain case and approval binding predicates, metadata filtering, public selectors and mutation authorization are unchanged. No cross-request identity or privilege caching.
- Retain the exact three-query customer audit budget and the 15-query 360 ceiling. Baseline local trace reproduced 4 and 18; corrected tests passed at 3 and 15. Added coverage of revocation with a stale Python actor, broad ordinary Executive rights retained, and both the customer history and notification chrome hiding IW13-linked records.
- Local target suites: 95/95 SQLite (9 modules: core.tests_help_center, core.test_help_center_v2, internal_ops.test_iw64_customer_privacy, internal_ops.test_iw67_69_operations, internal_ops.test_iw13_foundation, internal_ops.test_iw13_security_operations, internal_ops.test_iw13_safety_cases, internal_ops.test_approval_scope, internal_ops.test_record_scope, all under apps); 83/83 PostgreSQL rehearsal (same first seven modules). PostgreSQL 16.2 local distribution still lacks pg_trgm: only the two older search-index migration operations 0015/0017 were omitted in memory; actual tracked migrations were unchanged. Full CI reruns on the feature PR after the consolidated correction.
- Initial PostgreSQL regression logged 97 skips: 69 dedicated/opt-in browser tests, 23 optional search/model/vector/real-photo environment tests, 4 opt-in visual-search concurrency tests, and 1 SQLite-only table rebuild test. All eight PostgreSQL-required test names in `scripts/report_test_skips.py` were individually confirmed passing in the initial log. This is a review of the failed run's evidence, not a substitute for the successful-summary/skip-policy gate on the new run. Dedicated browser, semantic and selfie gates passed on the initial candidate; explicitly opt-in real-photograph tests remain outside this validation unless separately authorized. No skip rules or thresholds modified.

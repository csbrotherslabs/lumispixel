# IW13 Batch A — Domain Foundation & Access Governance

Base: verified dev commit `84766d7a37dd0a7eb8ce164896009f851dd2911b` (IW12). This batch creates a restricted, server-side foundation, not a production Trust & Safety launch or a claim of legal compliance.

## Domain boundaries

| Foundation | Restricted record | Later, explicitly out of scope |
|---|---|---|
| Security | SecurityIncident: classified intake identity | Security event ingestion, incident lifecycle/response, account and gallery enforcement |
| Trust & Safety | TrustSafetyCase: classified intake identity | Reporter/subject identity, moderation, customer reporting, appeals, communications |
| Privacy | PrivacyRequest: classified intake identity | Identity verification, deadlines, export, correction, deletion, fulfillment tasks |
| Compliance | ComplianceObligation: classified review identity | Retention policy/schedules, legal holds, policy evidence/obligation lifecycle |
| Evidence/remediation | EvidenceReference and RemediationAction | Raw uploads, sensitive evidence storage, automated enforcement and execution |

IW11 system incidents remain operational reliability records. IW8 support, IW12 automation/email, existing approvals, AI/billing, customer and employee lifecycle retain their respective owners and execution paths. No duplicate support inbox, operational job, dashboard or approval engine. No new HTTP or customer routes, public signals, admin registration, email, scheduled jobs, or third-party integrations are enabled. The existing approval notification contract is used only for intentionally requested reviews.

## Access matrix

| Active, verified identity | Case read/manage | Assignment | Evidence | Remediation |
|---|---|---|---|---|
| Trust & Safety department | Own assigned records only | No | Link and read with original source authorization | Request and view own reachable proposals; no review |
| Executive department | No implicit case access | No | No | Independent review of bound, sanitized proposals; no execution |
| Other employee departments / executive role alone | No IW13 access | No | No | No IW13 grants except explicit department grants |
| Active verified superuser | All four domains | Yes, audited | Case and independently authorized source | Request/review, never review own, never execute |
| Anonymous, ordinary customer/photographer, suspended, unverified, restricted or required-password-reset identity | Denied | Denied | Denied | Denied |

Capabilities extend the existing known-capability registry; the Trust & Safety department is protected against HR privilege escalation both in employee assignment and organization editing. Existing Executive assignment authority is reused; no new employee assignments are seeded. The Executive **department** is the independent review authority, not a general executive-role flag outside that department. An Executive reviewer does not gain case or evidence access.

## Integrity, threat model and service contract

- Four separate typed UUID-backed records, closed classifications, nullable assignee and opening actor, revision and timestamps. Creation assigns the investigator to their own case; administrator-created records start unassigned. Assignment explicitly validates qualified target and expected revision.
- All supported mutations require fresh authentication, appropriate active organization and capabilities, and case scope. Governing writes lock the seeded provisioning row, then identities, role/department and case rows; existing approval decision first locks its approval. No IW13 case command acquires an already-existing approval row lock. Cooperating provisioning operations and review serialize on the common lock. This intentionally prioritizes consistency over write throughput; reassess at final load testing.
- Evidence is a typed foreign-key reference to a known existing internal audit event. Exactly one parent, per-parent/source uniqueness, no payload copies, no file storage/URL, no names or free-form descriptions. Every read rechecks case and original source permission, projects only reference/category/action/time, and records an audit event. Deleted source references cannot be read. Other case audit targets and generic IW13 approval events cannot be linked across cases.
- Remediation is a typed, review-only proposal (one action per case/revision/classification), bound transactionally to the existing approval. Exact server-owned title, reason, action, scope and version are validated; generic approval creation and generic execution are denied. Positive review revalidates requester and assignment revision, prohibits self-review and requires distinct review authority. Reassignment invalidates an old proposal for new positive decisions; historic accepted decisions do not authorize action. A stale pending proposal can be cancelled by an authorized administrator. Fixed decision/cancellation labels prevent copying sensitive context into generic approval text.
- New case audit tuples are positively scoped before projection and exports; new approval audit rows use bound approval visibility, including for broad existing approval readers. No customer subject identity, raw media, biometric data, tokens, claims of verified incident, or arbitrary evidence text in new case models. Normal case servicing uses the dedicated commands; direct privileged ORM/SQL maintenance is outside the application authorization boundary.
- Composite assignee/creation/id indexes, foreign-key indexes, unique partial constraints and assignment-revision validation provide bounded record lookup and idempotence. Case scopes are reusable querysets, not cached authorization. No widening of existing customer/workspace/automation policies.
- A failed audit or approval creation rolls back its mutation. No remediation changes customer accounts, galleries, permissions, financial records, privacy data or external systems. Future execution must add a distinct authorized domain operation with fresh review-evidence and revision validation.

## Deployment and acceptance

Migration `0033_iw13_domain_foundation` depends on the IW12 migration; it adds six tables and expands the existing approval kind choices. No historical migration has been edited, no data backfill, employee promotion, or production configuration required. Do not run rollback after real records exist without an approved export/retention plan; reversing the migration drops the new tables. Disable/write-stop future domain callers first.

Run focused Django checks, schema drift checks, the IW13 foundation suite, and the explicit PostgreSQL concurrency acceptance module before continuing. Existing GitHub workflow definitions, gates and required contexts remain intact. No PR, manual workflow run or merge until final acceptance. For a complete acceptance gate run against the repository's PostgreSQL 18 environment with pg_trgm available, then existing regression/browser/performance/security suites and full required CI. Batch A is not a compliance certification: retention periods, jurisdictional deadlines, legal holds, evidence classification, identity verification, and enforcement/appeal policies require separately approved workflows before launch.

### Local acceptance evidence

- `DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py check --settings=config.settings_test`: no issues.
- `DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py makemigrations --check --dry-run --settings=config.settings_test`: no migration drift.
- `DJANGO_DEBUG=1 LUMISPIXEL_TEST_SQLITE=true python manage.py test apps.internal_ops.test_iw13_foundation apps.internal_ops.test_capabilities apps.internal_ops.test_approval_validation apps.internal_ops.test_employee_security apps.internal_ops.test_approval_scope apps.internal_ops.test_audit_security apps.internal_ops.test_record_scope apps.internal_ops.test_iw7_organization.OrganizationAcceptanceTests --settings=config.settings_test --verbosity 1 --noinput`: 58 passed; the final updated IW13 test module also rerun separately, 13 passed.
- PostgreSQL 16.2 isolated local rehearsal: 15 passed (13 foundation tests and 2 concurrency tests), including actual IW13 migration, constraint enforcement, UUID normalization and concurrent request/reassignment. The provided PostgreSQL distribution lacked pg_trgm, so an in-memory local runner omitted the existing unmanaged trigram-index DDL in migrations 0015 and 0017 only; no tracked migration files or schema state changed. This is **not** the unmodified full PostgreSQL 18 CI gate. For final acceptance use the unmodified migrations and run `python manage.py test apps.internal_ops.test_iw13_foundation apps.internal_ops.iw13_concurrency_acceptance --settings=config.settings_test --verbosity 2 --noinput` with an isolated PostgreSQL 18 test database.
- `git diff --check` and staged equivalent: clean. Browser/visual, performance and full repository CI deferred. Existing workflow triggers checked: feature-branch commits alone do not trigger required or discretionary PR/dev workflows.

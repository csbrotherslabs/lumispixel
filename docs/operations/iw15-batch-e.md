# IW15.6 — Report Generation, Exports & Distribution (Batch E)

2026-12-17. Owner authorized E after reporting 124/124 local tests passed
(51.405s). Verified feature branch at Batch D
`cf51f549c3455f6056dfd83dc865a5ebd9d5f0f3`, 4 ahead / 0 behind
dev `f7610027c83d65d122117fdb97f4808f7cba8574`, no open IW15 PR.
No release, merge, production activation or discretionary CI approved.

## Implemented execution and storage

- Preserve original owner/token admission, period/currency, definition version,
  isolated-test guard, atomic audit and cancellation contract. Admission is
  separate from artifact generation; worker requires both current generate and
  export privileges, report dependency grants, active verified identity and
  matching version. No ordinary export grant expanded. Five IW13 governance
  definitions remain preview-only (no admission, generation, scheduling/export).
- Add migration 0041: ReportSchedule, ReportArtifact, request schedule linkage
  and notification flag, run safe error code, dispatch/expiry indexes and
  constraints. Existing request/runs retained. Request status plus latest
  attempt and artifact expiry/purge state are library status evidence.
- Celery tasks execute_internal_report and scan_internal_reports reuse existing
  queue conventions. No AutomationJob with invented photographer ownership,
  no Beat registration. Scanner batches at most 20, dispatches UUIDs only,
  recovers stale claims through durable eligibility, retries broker dispatch
  on later scans. Scanner/manual retry dispatch limited to isolated memory
  broker; tasks disabled outside isolated settings. No production flags added.
- Lock order schedule -> request -> run; unique active run/attempt constraints
  plus run identity fence. Claim lease 5 minutes, worker limits 90/120 seconds,
  at most three attempts, one-minute backoff for transient rendering and
  expired claims; denied access terminal. Manual recovery requires owner,
  recovery plus source/export/generate privileges, eligible failed/stale
  attempt; no timestamps or attempt counters reset. Audit/notice/artifact
  publication atomic. Existing cancellation before execution unchanged.
- Reuse all 27 non-governance authorized projections. One minimized document
  schema, exact decimal strings, current/prior/trend rows, state, coverage,
  definitions, currency and authorized source lineage, specialized plan/cost/
  inventory/segment/worker evidence. No raw snapshots or suppressed cohort
  lineage; no external URLs in report content. SHA-256 digest of canonical
  document, content checksum, version and run pin the artifact. Re-observe
  before publication; source changes cause retry, not silent publication.
  PDF uses ReportLab, XLSX uses openpyxl, CSV stdlib. Formula-prefixed CSV
  strings neutralized, Excel cells forced to exact string type (including
  decimals beyond Excel's 15-digit precision). PDF escaped text, repeating
  header, page footer, source/coverage notes. No real production data.
- Initial intentionally bounded storage choice: transactional private DB
  binary artifact (one per request) rather than external object I/O. 3,500
  rows, 4,096 characters per cell and 2 MiB per artifact limits; larger
  documents fail closed. Seven-day provisional expiry, bounded cleanup
  erases bytes of expired or owner-deleted artifacts and preserves metadata
  for activity/history. New request token creates new immutable version;
  expired/purged successful requests never regenerate automatically. Backup
  retention and production storage budget/retention policy need approval.
- Owner-scoped metadata library, 20 default/50 max with keyset cursor, never
  selects payload. Definition/source access revalidated. Download requires
  owner, active identity and export/source grants, current definition,
  successful matching run, unexpired/unpurged artifact, current source digest,
  length/checksum and atomic audit. All replaced/changed/now-suppressed or
  otherwise unavailable evidence invalidates download until new authorized
  generation; fresh preview reads are bounded but may add latency. Protected
  cohort differencing/deletion review required before activation. No cache,
  attachment only, fixed filename and no-sniff; unauthorized requests 404.
  Source data can change immediately after the revalidation (not a global
  atomic snapshot); no claim of recall of a previously downloaded document.

## Scheduling and delivery

Daily UTC midnight, weekly Monday UTC, monthly first and quarterly calendar
boundaries; previous closed period, leap/quarter lengths, no DST ambiguity.
Unique owner/token schedule admission; deterministic UUID5 occurrence token
bound to schedule in same transaction. No adopting an ad hoc request with
the same token. When overdue, only latest fully closed slot is materialized,
older missed slots skipped; no unbounded backlog. Pause/resume and bounded
owner list; resumption starts at next future boundary. Revoked, mismatched
or invalid schedules fail closed and pause. Scope, cadence, format, currency
and notification preference immutable; new token for changed schedule.
Owner only, no arbitrary email/recipient list. Scheduled optional generic
in-app notice uses existing notify_user and NotificationEventReceipt; atomic
publication and deduplication. No external mail from scheduled workers.

Explicit separate owner email handoff service queue_report_email integrates
existing EmailIntent, queue_transactional_email, encrypted message,
suppression and retry machinery; existing lifecycle eligible allowlist gains
iw15.report.ready, checks owner verified exact current address, distribution
and source/export authority, unexpired artifact, matching request/run,
source digest, event identity and expiry before existing sender claims.
Only isolated settings, locmem backend, SMTP-to-locmem and memory broker
permit invocation or lifecycle eligibility. Generic authenticated report
link only, no data or attachments; no user-supplied address. No email
activation outside test settings, no scheduled external email configuration,
no messages sent in this environment. Approved production policy, recipient
administration, delivery observability and revocation/privacy review remain
release gates.

## Validation and scale

Compiled implementation/migration/tests; dependency-light harness retained
A–D scope, metric, suppression and status assertions, exercised actual
ReportLab 4.4.10/openpyxl 3.1.5/stdlib renderers and reopened Excel/parsed CSV,
checked PDF signature and deterministic source digest. Renderer-only 92-day
synthetic OP05 2,538 rows: CSV 923,270 bytes ~0.1s; XLSX 165,783 bytes ~0.33s;
PDF 234,498 bytes ~3.0s. Synthetic empty/retained mock evidence, not DB, queue
or production latency; worst legitimate populated artifacts may hit hard
budget. Full Django/celery/DB unavailable here; 16 additional integration tests
written, not executed, including migration-compatible model and worker state,
revocation, formula injection, scheduling collision, bounded cleanup,
manual recovery and local-memory Email Operations lifecycle. No real emails.

Owner local validation (new dependencies already listed in requirements.txt):

    python -m pip install "reportlab>=4.4,<5" "openpyxl>=3.1.5,<4"
    python manage.py check --settings=config.settings_test
    python manage.py makemigrations --check --dry-run --settings=config.settings_test
    python manage.py test apps.internal_ops.test_iw15_execution apps.internal_ops.test_iw15_foundation apps.internal_ops.test_iw15_business apps.internal_ops.test_iw15_finance_resources apps.internal_ops.test_iw15_operations apps.internal_ops.test_email_operations_gate apps.notifications.test_iw12_email_evidence --settings=config.settings_test --noinput

No migration applied to production; test DB must apply 0041. Pending owner
runtime tests, migration drift/restore, PostgreSQL concurrency, production
data-governance, storage/cleanup benchmark, full PDF visual inspection and
final CI. Await approval for F (premium workspace), preserve disabled live
execution and delivery. G must measure actual end-to-end performance and
verify security before any independently authorized activation.

Owner reported **87 tests passed in 26.870s** on the Windows workspace and
directed IW15.7 Batch F. Exact tested commit, migration drift and system-check
output were not provided. This records owner acceptance, not independent
runtime reproduction or release approval.

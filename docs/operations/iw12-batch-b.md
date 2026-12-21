# IW12 Batch B — Business Workflow Automation & Recovery

## Source contracts and inventory

Authoritative source records are not duplicated. A single OperationalException per source and primary key is a durable finding and operator lifecycle, not a business-state authority. Distinct business checks and explicit email intents can reference the same communication; do not sum those findings as unique customers or obligations.

| Domain | Source and evidence |
| --- | --- |
| Account verification/password reset | accounts/services.py, accounts/recovery.py; EmailIntent, guarded delivery; verification cohort only after cutover |
| Photographer onboarding | accounts/onboarding.py, dashboard/onboarding.py; domain state, no new communication obligation inferred |
| Studio/team invitations | dashboard/team_invitations.py; guarded email; studio invite cutover cohort; inbox event_signals |
| Client/gallery invitations | galleries/services.py; guarded gallery invite outbox; gallery workflow |
| Lead | notifications/event_signals.py; recipient-scoped inbox receipt, not mandatory email |
| Booking | workflows/signals.py; marketplace/booking_approval.py; booking acknowledgement cohort and notice email intents |
| Contract | clients/contracts.py; review/signed email cohorts; workflow rule |
| Invoice | dashboard/invoices.py, workflows/services.py; financial issuance, draft preparation, communication intent separately |
| Payment and reminders | dashboard/financial_automation.py, workflows/tasks.py; receipt and balance/invoice reminder outbox |
| Gallery | workflows/services.py, notifications/reminders.py, event_signals.py; gallery preparation, publication, expiration, inbox evidence |
| Subscription | billing/services.py, billing/signals.py, notifications/event_signals.py; subscription transition and inbox notification |
| Storage | notifications/reminders.py; owner inbox warning |
| AI credit | existing resource/accounting records; no independently verified mandatory notification obligation in this batch |
| Support | internal_ops/support_notification_events.py, support_notifications.py; durable support event and separate transport |
| Employee invitation | internal_ops/employee_services.py; guarded intent and email |
| Professional assignment | dashboard/assignment_events.py, assignment_reconciliation.py; durable event plus conditional communication |
| Admin/system alerts | internal_ops/system_monitoring.py, IW11 incident engine; no competing infrastructure incident |

This is a source-level inventory, not a proof that every producer or every live configuration is covered. Producer call-site inventory can be generated from the repository using scripts/iw12_producer_inventory.py; dynamic aliases and conditional behavior require review. No new mandatory email for inbox-only events. No new payment provider, checkout or commercial terms.

## Reconciliation

Platform, photographer workflow, support notification, email intent, email submission and seven existing business-to-outbox checks feed the exception projection. Independent discovery cursors scan bounded candidate pages, then wrap; active rows are independently rechecked oldest-first. One scheduled task every five minutes on the default queue. No provider call, resend, token regeneration or financial repair. Existing aggregate alerts are preserved until IW12.13 establishes IW11 ownership. Source missing or disabled business cutover is unavailable, never success. If a business record leaves the eligible cohort before evidence is observed, its exception remains unavailable for investigation; do not assume completion. Outbox existence is not transport acceptance; transport acceptance is not recipient delivery. Cancelled/expired submission is a disposition, not a delivered email.

Acknowledge, assign, retry and evidence-based resolution are POST-only; active superusers only, reloaded at the service boundary. Assignment is limited to active eligible superusers. The directory is sanitized, count-free keyset JSON for future premium UI. Recovery stays pending until verified disposition. Exceptions reopen on recurring/new findings. Audit records contain source identity and operator reason, never raw payload. Operator reasons must not contain secrets. Retention and delegated scoped access remain later work.

## Recovery

Explicit permanent contract errors stop immediately; unknown errors retain bounded retries. Platform and support manual retries are lifetime bounded; workflow recovery requires a durable failed/interrupted attempt, enabled owner-matched rule, no legacy ambiguity, and one audited additional cycle capped at 12 total attempts. No retry through exceptions for email or inferred missing business communication. Invoice preparation serializes with manual invoice creation at the photographer lock and rechecks signed contract; financial completion checks current paid state. No financial issuance or payment rules replaced.

## Acceptance

Run on isolated PostgreSQL:
    python manage.py test apps.automation.test_iw12_execution apps.automation.test_iw12_obligations apps.workflows.tests --settings=config.settings_test --noinput --verbosity=2
    python manage.py makemigrations --check --dry-run --settings=config.settings_test

Existing full CI is preserved. New focused tests cover evidence separation, bounded cursors, stale/missing evidence, recovery budget, operator audit and endpoint authorization. Runtime results are not claimed until measured. Batch C owns transport retry classification, provider recipient outcomes, suppression and email recovery; Batch D owns metrics/alert integration; Batch E owns rendered workspace; Batch F owns scale tuning and concurrency/security matrix. No production deployment.


### Mixed source identity correction

The exception directory uses a canonical string source identifier because User has a UUID primary key and execution tables use integer keys. Scan cursors serialize the native key but decode through the source model before filtering/ordering, never lexicographically compare numeric identifiers. Assignment accepts a UUID and retains active-superuser checks. Migration 0004 preserves existing exception and audit identities, converts any representable historical account UUIDs, and resets discovery cursors for safe deduplicated replay. It is intentionally forward-only because UUID values cannot be converted losslessly to bigint. No production migration was executed.

# IW12 Batch A — Unified Execution Foundation

Base: 13e2ac14c5c2f34973ca79e0cf91cacb7dcb6a3f. No provider or production configuration changes.

## Execution contracts

- Platform AutomationJob and photographer AutomationExecution remain authoritative. SupportNotificationEvent remains domain-owned; queued support status means notification records committed, not email delivery. EmailIntent/EmailDelivery own communication obligations and submissions.
- Shared operational states normalize queue and legacy uncertainty without rewriting history. Workflow terminal failures are no longer blindly replayed; legacy failed rows remain terminal pending governed review.
- Claim transaction commits an attempt number and running state before executing. The handler transaction locks the same row and validates the number, then commits database effects and terminal state together. An interrupted handler rolls back its database effects. The stale scanner records interruption after the configured hard-limit safety interval; it skips locked rows. Late workers cannot finalize an older claim.
- Handlers must be transactional database effects only; external calls require existing outbox contracts. Successful execution does not assert downstream recipient delivery.
- Workflow attempts default to six. Platform retains the registered automatic budget and allows at most one additional audited recovery cycle, capped at twice the registered budget; previously extended legacy budgets cannot be extended again. Jitter is bounded. Worker retry transport is not the authority for business retry.
- Repeated broker dispatch remains possible and harmless to transactional effects. Broker error leaves a durable eligible row. Dedicated dispatch throttling and broader domain exception policies are follow-up work.
- Existing superuser boundary is unchanged; recovery reloads the actor. No new employee grants.

## Producer inventory (source-level, not exhaustive)

Confirmed paths: account verification and password recovery (accounts/services.py, accounts/recovery.py); photographer rules (workflows/signals.py, services.py, tasks.py); invoice issue and reminders (dashboard/invoices.py, financial_automation.py); receipt and balance reminder (dashboard/financial_automation.py); studio invitation (dashboard/team_invitations.py); employee invitation (internal_ops/employee_services.py); support events (internal_ops/support_notification_events.py, support_notifications.py); gallery expiry and storage warnings (notifications/reminders.py); professional assignments (dashboard/assignment_signals.py, notifications/tasks.py). Scheduled registrations in config/settings.py. Registry is an allowlist; dynamic registration and every remaining nested producer must still be audited before expanding handlers in Batch B. Lead, subscription, AI credit, client invitation, and other producer coverage are not certified by this list.

## Baseline and validation

Use the identical baseline test module on the pinned base and candidate. Only isolated PostgreSQL test databases are supported. A small synthetic population (0 and 1,000 records per domain; 20 warm HTTP samples per route) records real p50/p95 and query counts; it is not an enterprise-scale acceptance benchmark. Do not infer baseline results until logs exist. Later batches add realistic distributions, query plans and contention, cold measurements, incremental rollups, and the full 8.1M-record acceptance population.

Focused tests:
    python manage.py test apps.automation.test_iw12_execution apps.workflows.tests config.test_celery_reliability --settings=config.settings_test --noinput
    python manage.py makemigrations --check --dry-run --settings=config.settings_test

Baseline:
    python manage.py test apps.internal_ops.iw12_baseline_acceptance --settings=config.settings_test --noinput

The PostgreSQL CI job measures the pinned base in a detached worktree using the same test file, then candidate. No performance threshold relaxation or production calls. Full existing regression remains required.

## Rollout and compatibility

Drain old automation and workflow workers and scheduler before migration/worker replacement. Old workers do not understand new workflow retry semantics or platform running claims; mixed-version execution is unsupported. Migrations are additive; do not reverse them while new claims are outstanding. Legacy attempt history is not fabricated. Review historical failed and ambiguous rows without automatic replay. Current operational dashboards are intentionally not redesigned in Batch A. Remaining support attempt history, obligations, exception governance, provider evidence and scalable reporting are later batches. No deployment or merge authorized.

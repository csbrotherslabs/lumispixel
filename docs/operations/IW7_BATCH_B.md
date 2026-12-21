# IW7.5–IW7.7 — Organizational administration

One additive nullable Department.leader FK migration; no access grant or historical data backfill. Leadership is informational and requires a current eligible employee of that department. Employee edits cannot strand a leader. Department/role IDs and role department binding are immutable in workspace services. Executive roles cannot be edited in workspace; protected HR/Executive department metadata and ordinary scoped role operations require existing executive-assignment authority. Seeded department status is protected. Ordinary role creation never sets executive/staff flags. Department/role status changes cannot implicitly grant or revoke access to non-terminated employee records. Retiring custom departments requires inactive roles, cleared leadership, and no open tickets or outstanding approvals.

Writes reuse the executive provisioning row lock, fresh actor checks, optimistic version checks, and transactional audit evidence. Ticket routing and approval creation lock the selected department before accepting it. Existing superuser admin/ORM/bootstrap bypass remains a trusted repair boundary, not a delegated workspace path. Global account changes can still make a leader ineligible; cross-workspace lifecycle coordination remains Batch C. Existing email setup links bind to assignment timestamps, so metadata changes may invalidate outstanding links; resend using existing workflow. No capability matrix editor, protected privilege change workflow or new permission engine. Role preview is the exact shared assignment policy, not a grant of record actions or superuser powers.

Organization chart uses scoped roots and one branch at a time, with exact visible employee ID navigation (including legacy rootless cycles), signed keyset pagination and dedicated reasoned manager changes. It deliberately does not fetch a full recursive tree or reveal hidden parent records.

## Local validation (Windows CMD)
```
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw7_organization apps.internal_ops.test_employee_security apps.internal_ops.test_iw7_acceptance apps.internal_ops.test_capabilities apps.internal_ops.test_approval_validation apps.internal_ops.tests_ticketing.SupportTicketingTests.test_employee_can_assign_update_and_note_ticket --settings=config.settings_test --noinput > iw7-batch-b.log 2>&1
```
Use local PostgreSQL for the included competing-reporting-change test. The single run includes the directly affected capability, approval validation and ticket update regression checks. Broader regression and browser checks remain in final acceptance unless a failure indicates otherwise.

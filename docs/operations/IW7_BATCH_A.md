# IW7.2–IW7.4 — Employee Operations Experience

Read-only command center, directory and profile enhancements. No schema, permission grant, employee status transition, email writer or CI configuration changes. Existing employee routes and actions remain intact. The manager-only overview is at `internal_ops:employee_command`; the ordinary directory stays available under its existing access policy.

## Metric contracts
- Total: all visible employee profiles. Active, invited, leave, suspended and terminated: employment status only.
- Access eligible: existing SQL directory eligibility (IW5 contract), not proof of successful sign-in; active eligibility exceptions = active minus eligible. The superuser entry exception is not counted in organizational eligibility.
- Password setup required: active with Django unusable-password prefix; not an employee onboarding completion flag.
- Department distribution: active status, including unassigned. Links use the same directory predicates.
- Pending employee access approvals: existing visible approvals scope, pending EMPLOYEE_ACCESS kind only.
- Onboarding attention: up to ten most recently created invited or active password-setup-required profiles. Current invitation evidence comes from exact supersession scope and validated delivery binding; no message, token, recipient, raw context or provider error is rendered. Sent does not mean accepted or delivered.
- Profile counts and histories use existing record scopes. Effective capabilities are the existing resolver's output and are not record-action authorization. Ordinary peers cannot see private access/onboarding/ticket evidence.

## Validation
Run targeted tests once after Batch A (Windows CMD):
```
python manage.py test apps.internal_ops.test_iw7_acceptance apps.internal_ops.tests_employees apps.internal_ops.test_record_scope --settings=config.settings_test --noinput > iw7-batch-a.log 2>&1
```
Final broader regression/browser checks remain in IW7.12–13. Invitation acceptance, dedicated onboarding lifecycle, role mutation and governance execution are intentionally deferred to subsequent batches.

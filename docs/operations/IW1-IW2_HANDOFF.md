# IW1 conditional handoff / IW2.1 entry policy

Owner requested proceeding with upgrades rather than completing additional manual diagnostic runs. IW1 is accepted for implementation, not fully runtime-certified.

Reported local checks: 100 internal tests and 22 shared performance tests passed; no migration changes. Browser fetch benchmark: 78/78 HTTP 200 across 13 list/dashboard routes. Server profiling is partial. Do not treat the HTTP baseline as LCP, p95 or production throughput. Remaining detail routes, query growth, runtime authorization and browser measurements move into IW2/IW3/UI validation. Preserve security checks and CI; no deployment or merge authorization.

## IW2.1 scope
Centralize entry eligibility in internal_ops/access.py; require active user, employee, role, department and consistent organizational assignment for ordinary employees. Company-wide roles may have no role department, but the employee must have an active department. Keep the existing active-superuser administrative route. Apply the same eligibility predicate to support. Join role and department in the existing GET/HEAD employee snapshot to avoid extra lazy lookups there.

This is entry authorization only. It does not solve module permissions, approval execution, employee provisioning or escalation, or all record scopes. Existing invitation/provisioning rules are not changed by this slice; address those before release. Existing employees with missing/inactive/inconsistent assignments will no longer enter the internal workspace. Before release, an authorized administrator must inventory such employees in the intended environment and verify approved roles/departments. Never auto-assign privileged roles. Maintain an active superuser recovery path. No schema change or data migration in this slice.

## Validation (not yet executed on this branch)
Windows activated environment, isolated loopback PostgreSQL:
```cmd
python manage.py test apps.internal_ops.tests apps.internal_ops.tests_employees --settings=config.settings_test --noinput
python manage.py test apps.internal_ops apps.core.test_ip2_shared_performance --settings=config.settings_test --noinput
python manage.py makemigrations --check --dry-run --settings=config.settings_test
```
Review role-less employee provisioning/invitation behavior and cross-workspace navigation before merge. No production test or mutation.

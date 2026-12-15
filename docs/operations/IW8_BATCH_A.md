# IW8 Batch A — Support Operations Experience
Base: 444cb2c429bc3990037af4eea274c2a47aca6466.
- Separate read-only command center at /internal/tickets/overview/; existing ticket directory and ticket details retain their URLs.
- Canonical IW5 support timing selectors shared with reporting drill-downs. Live counts and period cohorts are distinguished. No SLA targets inferred. Workload panels list top eight visible groups; no global snapshot exposure to limited staff.
- Directory uses existing count-free forward keyset window with 50 records, stable timestamp and PK sorting, category, department, exact employee ID, active and priority filters. No total count or arbitrary page jumps. Existing mine/overdue/unassigned URLs still work. Invalid/outdated cursors are navigation only.
- Ticket 360 adds up to eight scoped related requests, twelve projected audit events (existing audit permissions; no raw metadata), recorded due/response/resolution evidence. Customer-facing Help Center, existing mutation and attachment contracts retained.
- No migrations or new dependencies. Bulk mutation, new department scopes, SLA policy and lifecycle work deferred to Batch B; historical intelligence to Batch C. No production cutover performed.
- Reporting drill-downs preserve cohort cutoff; current ticket status and late-arriving replies may change between requests. Department/owner options are scoped and bounded; current assignment control remains the existing manager form.
- Validation from local Windows CMD with test settings:
  python manage.py test apps.internal_ops.test_iw8_batch_a apps.internal_ops.tests_ticketing apps.internal_ops.tests_support_hc5 apps.internal_ops.test_iw5_intelligence apps.internal_ops.test_iw5_dashboard apps.internal_ops.tests_sidebar --settings=config.settings_test > iw8-batch-a.log 2>&1
  python manage.py test apps.internal_ops.support_browser_acceptance --settings=config.settings_test > iw8-batch-a-browser.log 2>&1
- Runtime validation pending. No merge or deployment authorized.

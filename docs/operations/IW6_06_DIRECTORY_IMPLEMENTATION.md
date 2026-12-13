# IW6.6 — Enterprise Customer Directory
Implementation contracts (.1–.8); acceptance harness in follow-up. Existing URL names and metric drilldown URLs remain. All Customers points to operational cohort. Legacy /customers/ still means profile population and retains existing plan display; old type=client/photographer inclusive, existing account detail unchanged. Expanded cohort shows member-only identities and no dead detail link; no new subscription/financial fields there. User UUID canonical, current classification from IW6 identity predicates, existing cohort/date and security-capability enforcement via live_cohort. No lifecycle actions.
## Search and paging
Full syntactically complete email exact case-insensitive via Lower unique index; UUID exact; remaining input literal icontains on account email/name and profile display/business names, two-token first+last matching; 1–2 characters case-insensitive field prefix. Search max 254, no control chars. Match semantics intentionally differ from old full-email/short substring; no CRM or delegated studio name search. Source ID union separated from bounded candidate selection and hydration; subscription joined only for legacy selected rows. No global count, OFFSET or per-row queries. Current-state keyset newest/oldest by joined+UUID, signed route/filter/actor binding, next/previous/first; old/invalid cursors reset first page. Concurrent changes can shorten page or alter live results; not snapshot pagination. Status unknown bucket, inclusive/exclusive identity filters, workspace type owner-only; invalid inputs 400. Filter scope reapplied on hydration. Summary reads IW6.5 versioned snapshot, explicitly unfiltered and stale/unavailable; no exact filtered totals. Legacy compatibility context uses minimal projected objects.
## Index migration
0015 internal_ops, dependency accounts 0015. PostgreSQL-only SQL-managed six UPPER(field::text) GIN trigram indexes aligned with Django case-insensitive lookups, plus one composite B-tree (account_status, date_joined DESC, id DESC) for selective status paging. CREATE EXTENSION IF NOT EXISTS pg_trgm requires permission. Non-atomic concurrent builds; detects invalid indexes on rerun; inspect actual catalog and drop invalid index concurrently before retry. Extension retained on rollback. SQLite functional fallback, no equivalent performance guarantee. No ORM index state change, no makemigrations drift. Existing recent and Lower(email) indexes retained. Test locally; do not run on production without DBA extension, disk, index validity/lock, connection and deployment review. No production scheduling or new dependencies.
## UI
One shared directory component on both routes; existing navigation, compact summary, live filter toolbar, avatars, status and classification, owned business names, mobile scroll region, read-only action links, first/previous/next. Reuses premium style. Metric cohort and UTC date filters retained. No customer detail redesign. Query target <=10 HTTP SQL, mean <=250ms p95<=400ms on local synthetic moderate/enterprise. Actual query plans and performance not established until acceptance runs. 

## Acceptance (.9–.10)
13 new functional tests, local PostgreSQL benchmark and four-width browser test. Functional: population, exact and source search, prefix/literal, composed filters, cohort/date, freshness, tied bidirectional pagination, cursor route/actor/filter tampering, security/revocation, bounded allowlist, no provisioning/count/offset, invalid input and read-only. Regression IW3 fixture explicitly refreshes summary before asserting measured count; missing snapshots no longer manufacture totals. PostgreSQL bench uses existing IW6 synthetic dataset plus membership-only and dual, ANALYZE before measuring, validates seven index catalog entries and captures sanitized actual plans. 19 scenarios per authorized role per scale, 20 samples default (1,140 timed requests per scale), strict mean 250ms/p95 400ms/10 SQL. Latency evidence pending; no claim indexes are selected until EXPLAIN review. Deep navigation walks 20 pages and checks 1,000 distinct IDs. Browser: 1440/768/390/320, filters, exact email, empty state, next/previous, focus and no document overflow.
```cmd
python -m compileall -q apps/internal_ops
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw66_customer_directory apps.internal_ops.test_iw65_customer_command apps.internal_ops.test_iw64_customer_privacy apps.internal_ops.test_iw6_identity_contracts apps.internal_ops.test_iw6_customer_identity --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.tests_customer_operations apps.internal_ops.test_capabilities apps.internal_ops.test_module_access apps.internal_ops.test_record_scope apps.internal_ops.test_data_projection apps.internal_ops.test_iw3_performance apps.internal_ops.test_audit_security apps.internal_ops.test_approval_scope apps.internal_ops.test_approval_validation --settings=config.settings_test --noinput > iw66-regression.log 2>&1
set IW6_SCALE=moderate
set IW66_SAMPLES=20
set IW66_EXPLAIN=1
set IW66_STRICT_LATENCY=1
python manage.py test apps.internal_ops.iw66_directory_scale_acceptance --settings=config.settings_test --noinput > iw66-moderate.log 2>&1
set IW6_SCALE=enterprise
python manage.py test apps.internal_ops.iw66_directory_scale_acceptance --settings=config.settings_test --noinput > iw66-enterprise.log 2>&1
set IW6_SCALE=
set IW66_SAMPLES=
set IW66_EXPLAIN=
set IW66_STRICT_LATENCY=
python manage.py test apps.internal_ops.iw66_browser_acceptance apps.internal_ops.iw65_browser_acceptance apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput > iw66-browser.log 2>&1
```
All gates pending owner execution. Do not merge or apply migration to production. Prior IW6.5 visual-only waiver does not extend to changed runtime retrieval.

Follow-up review: live_cohort validates every added filter's capability in the same fresh actor read and avoids the redundant population OR for narrower identity/workspace predicates. Status/date index added for selective status requests. Strict latency failures are accumulated and reported after all scenarios, preserving comparative evidence. Historical IW6 baseline harness refreshes snapshots explicitly so old callers remain compatible; rerunning it now measures the revised routes, not the historical baseline. Original measured baseline documents unchanged.

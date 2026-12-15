# IW8.14 — Customer Support Management release acceptance

## Release candidate and scope
Target: dev. Feature: feat/iw8-customer-support-management. Reviewed feature revision 3d5e50297db9fc4dfad437e8e4446b7648ace4ce; base 444cb2c429bc3990037af4eea274c2a47aca6466. At review, 18 commits ahead and zero behind. This final-stage commit adds release documentation and explicit support browser coverage to the existing Chromium CI job; no new required check names, runtime dependencies, business features, permission changes or migrations.

### Implemented scope
- IW8.1 audit; IW8.2–4 command center, count-free bounded directory and scoped Ticket 360; IW8.5–7 queues, lifecycle, explicit versioned SLA configuration and notification obligations.
- IW8.8–10 audience-specific drafts, operational intelligence and customer/employee/executive integrations; IW8.11–12 signed mutation requirements, private attachments, privacy projection, bounded assignment and aggregation/index optimization.
- IW8.13 and IW8.13.1 premium workspace presentation, responsive layouts, balanced card grids, hero control consistency, accessible exact-value reporting table, public/private composer separation.
- Existing Help Center workflow and permission matrix retained. No automatic activation of SLA targets or deployment.

## Prior acceptance evidence (reported local runs, not final-head certification)
| Stage | Passed / executed |
|---|---|
| A | 77/77 |
| B | 76/76 after targeted browser correction |
| C | 89/89 after targeted SLA fixture correction |
| D | 74/74 after targeted HC3 fixture correction |
| E | 21/21 |
| IW8.13.1 | 1/1 |

These are overlapping test executions, not unique tests. D's PostgreSQL 10,000-ticket synthetic workload yielded directory 7 queries / 46.83 ms, queues 8 / 28.84 ms, command 12 / 59.54 ms, intelligence 20 / 111.45 ms. All query counts matched baseline. These are local test-client measurements, not production latency, capacity or write-throughput certification. E and 13.1 browser acceptance covered 1440, 768, 390 and 320 px and strict customer/staff lifecycle; manual visual review is not equivalent to automated acceptance.

## Final local acceptance (Windows CMD; run from local feature checkout)
Use isolated local PostgreSQL and test settings. No production commands.
```cmd
git switch feat/iw8-customer-support-management
git pull --ff-only origin feat/iw8-customer-support-management
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw8_batch_a apps.internal_ops.test_iw8_batch_b apps.internal_ops.test_iw8_batch_c apps.internal_ops.test_iw8_batch_d apps.internal_ops.tests_ticketing apps.internal_ops.tests_support_hc5 apps.internal_ops.tests_support_hc6 apps.internal_ops.tests_ticket_attachments apps.internal_ops.tests_support_notifications apps.internal_ops.test_notification_visibility apps.core.test_help_center_v2 apps.internal_ops.test_iw5_dashboard apps.internal_ops.test_iw64_customer_privacy apps.internal_ops.test_iw67_69_operations apps.internal_ops.test_iw7_acceptance apps.internal_ops.support_worker_acceptance apps.internal_ops.support_browser_acceptance --settings=config.settings_test > iw8-final-acceptance.log 2>&1
```
The single log includes the targeted security/scale regression, public Help Center, notifications, cross-module regressions, worker and strict browser acceptance. The 10k workload is included in D's existing test, not a separate benchmark. Require no failures/errors or unexpected skips (especially PostgreSQL concurrency and Playwright). Fresh test DB exercises migration graph. Record actual test count and runtime after execution.

## Integration gates
Existing required CI Contract checks eight prerequisite jobs and itself (nine named gates). CI applies clean migrations, verifies drift, runs full SQLite/PostgreSQL suites, production contracts and Chromium golden paths. IW8 adds one browser test step and evidence artifact inside that existing job; no new gate or weakening. Require success on the integrated PR candidate for the current head/base, not prior revisions. A successful local run does not replace CI. Do not merge until local evidence, visual approval and all required CI gates are accepted and the owner explicitly authorizes merge.

## Migration and operational release notes
Chain: 0019_iw7_employee_lifecycle -> 0020_iw8_support_lifecycle_sla -> 0021_iw8_reply_templates -> 0022_iw8_support_indexes. 0020 adds three ticket fields and two SLA tables; 0021 adds reply library; 0022 adds six indexes. All additive; no default policy, backfill or destructive data migration. Static comparison reviewed; model drift must be confirmed by Django and CI. Standard index creation may block writes: assess production table size, lock duration, backup and restore readiness before migration. Do not reverse migrations casually: reversing 0020/0021 would drop recorded SLA/template data. If rollback needed after production deployment, assess data-preserving code rollback compatibility first; use verified backup/restore plan for destructive reversals.

Production checklist (separate approval, not performed here):
- Confirm private B2 ACL and no direct public URL or CDN access, Nginx legacy media denial, and legacy object integrity/placement; HC6 migration command is local-only, dry-run first; no automatic removal. Confirm existing attachment keys match ticket references; investigate mismatches without bypassing privacy controls.
- Set/verify DJANGO_DEBUG false and SUPPORT_REQUIRE_SIGNED_MUTATIONS true; reload stale browser forms; tokenless mode is compatibility only. Use trusted HTTPS public origin, correct private storage root outside media/static, appropriate secrets and normal CSRF/session settings.
- Verify Celery worker/beat reconciliation and delivery outbox in deployed environment. No new SLA targets until business approval; no historical SLA backfill. Record prospective elapsed 24/7 targets/reopen semantics when approved.
- Explicitly assess malware scanning, orphan storage retention/cleanup, historical audit handling, granular permission matrix and enterprise write throughput. No destructive cleanup or historical rewrite performed.
- Smoke-check support routes, customer reply/download, internal audience isolation, service reports and notification processing after authorized deployment. No deployment in this PR.

## Final state
Repository review and release plan prepared. Prior acceptance evidence retained. Final-head local acceptance, runtime migration drift, visual sign-off and CI are pending until observed. Production verification is outside the dev merge approval and must be tracked before deployment.

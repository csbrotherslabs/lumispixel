# IW6.3.2–8 — Operational identity service
Owner directed implementation of IW6.3.1–8. Activate only service API, not existing HTTP endpoints, IW5 keys or metric definitions. Source rules in IW6_03_01_IDENTITY_CONTRACTS.md remain separate from legacy. No new schema, data migration, cache, signals or provisioning. Existing user Lower(email) unique index, UUID PK, profile one-to-one indexes, membership user FK/unique studio-user pair and date_joined/UUID ordering are reused; no claim of actual planner choice before measurement.
## Substories
- .1 source contract + legacy tests (previous commit).
- .2 pure exclusive classification and minimal immutable Identity facts.
- .3 independent owned workspace key and bounded linked membership facts; valid active delegated roles only for qualifying flag; historical linked rows available for current operational customer. Canonical active owner marker is not delegated membership; diagnostic separates it from invalid active rows. Structurally valid manager/photographer row remains a membership fact even if its user owns that same workspace; ownership count still one. No workspace access granted by this layer.
- .4 member-only accounts included in service, regardless of login state, not in legacy directory. Invitations without linked user, CRM contacts, invalid delegated role, archived/cross-studio role, nonactive memberships excluded.
- .5 exact UUID and Lower(email) lookup; deterministic profile/membership-root candidate prefixes, per branch limit K+1, distinct membership user keys, global merge/dedup then hydrate at most K. No global count on page. Exclusive/overlapping filters, keyset (date_joined, UUID), max 100. Cursor is trusted typed internal state only; IW6.6 must sign and bind HTTP cursor to scope/filters, not accept raw cursor. Concurrent membership changes can shorten pages; no snapshot guarantee. Partial text search belongs to IW6.6. Full sort/scan inside a branch may still occur; measure plans before deciding on extra indexes.
- .6 population count single aggregate; reconciles distinct account grain and component overlap. Full aggregate and separate membership diagnostics for background/explicit reconciliation only, never per-page. Diagnostics and population are separate statements, not one snapshot; aggregate invalid active rows excludes valid canonical owner markers, unknown statuses separately. No repair.
- .7 legacy query and IW5 metric code unchanged; test old population alongside new. Namespace iw6.operational_customer v1 constant, not registered in IW5; IW6.5 must define aggregation/freshness separately.
- .8 normal test module and opt-in identity scale acceptance. No runtime proof until local tests. Service entry reloads actor's current employee assignment and enforces existing CUSTOMER_READ. No new grants, no raw emails/notes/tokens returned, no HTTP route, no access/audit bypass for future consumers (must enforce existing request auditing and field/record policies in IW6.4/6/7).
## Validation (Windows CMD)
```cmd
python -m compileall -q apps/internal_ops
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw6_identity_contracts apps.internal_ops.test_iw6_customer_identity apps.internal_ops.tests_customer_operations apps.internal_ops.test_capabilities apps.internal_ops.test_module_access apps.internal_ops.test_record_scope apps.internal_ops.test_data_projection apps.internal_ops.test_iw3_performance --settings=config.settings_test --noinput
set IW63_SCALE=moderate
set IW63_SAMPLES=30
set IW63_EXPLAIN=1
python manage.py test apps.internal_ops.iw63_identity_scale_acceptance --settings=config.settings_test --noinput > iw63-moderate.log 2>&1
set IW63_SCALE=enterprise
python manage.py test apps.internal_ops.iw63_identity_scale_acceptance --settings=config.settings_test --noinput > iw63-enterprise.log 2>&1
set IW63_SCALE=
set IW63_SAMPLES=
set IW63_EXPLAIN=
```
Moderate 10k legacy +100 membership-only, enterprise 100k +1k; owners 1k/10k, dual overlap 100/1000. Tied timestamps, interleaved profiles, two memberships each. Identity-only synthetic service measurements, no audit/gallery/HTTP/browser workload. Query ceilings hard (all 5, classified 3, exact 2); proposed 250/400ms reported, optional IW63_STRICT_LATENCY=1 only after baseline review. Extended 1M+10k opt-in after capacity/evidence review; not yet run. No final IW6 performance or concurrency certification. 

## Candidate-plan correction
Following the first scale run, membership branches now use scalar User PK lookup for date_joined and deduplicate before LIMIT, rather than joining the ordered global account population. Membership-only uses profile existence exclusions. The initial and corrected plans must be compared in local PostgreSQL; no new index or change to eligibility, query ceilings, routes or IW5 definitions.

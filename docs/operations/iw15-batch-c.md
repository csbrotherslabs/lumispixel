# IW15.4 — Financial & Infrastructure Reporting (Batch C)

2026-12-17. Owner authorized Batch C after reporting 58 passing local tests
for Batch B (42.290s). Same feature branch from B
`9c627f40b4ecb73824a4e7bb4aeeba56a19b4b6e`; dev baseline
`f7610027c83d65d122117fdb97f4808f7cba8574`.
No PR, discretionary remote CI, deployment or merge approved.

## Catalogue and reporting authority

All ten C report definitions advance to v2; 20/32 have full domain preview
adapters across B/C. Remaining operational/governance preview adapters belong
to D. Registry entries with source mappings alone are not complete previews.
The new shared preview facade dispatches only implemented B/C domains.
Definitions and their dependency authorizations are checked before reads and
again after reads. No new role grants, DB schema, public or internal routes,
scheduler, outbound delivery, capture jobs or live-provider read.

| Report | Authoritative evidence / behavior |
| --- | --- |
| FN01 Platform Revenue & Collections | IW9 explicit unverified provider evidence; revenue, collections, MRR, ARR unavailable, never inferred from prices or photographer payments. Superuser gate preserved. |
| FN02 Subscription Performance | IW5/IW9 operational subscription stocks, lifecycle flow counts and flags; paid churn, retention, MRR/ARR and provider health unavailable pending authoritative provider evidence. |
| FN03 Plans & Commercial Performance | Active subscriptions and lifecycle observations, latest closed-day plan counts only when same run and complete reconciliation to active total; verified empty distribution distinguished from unavailable. Plan names are current labels, not historical names. Cap at 100 plan rows. |
| FN04 Photographer Financial Activity | IW9 invoice and payment/refund/credit observations, explicit currency, superuser only; same-capture gross less refunds, complete daily coverage, signed net cash not profit, credits separate. |
| FN05 Financial Reconciliation | IW9 aggregate check findings and email uncertainty; scoped financial aggregate access, no record details. |
| IR01 Storage Utilization | IW5 logical gallery size/count/exclusions and quota observations; no physical storage inference from logical usage. |
| IR02 Storage Capacity & Reconciliation | IW10 committed/billed/reserved vs logical bytes; latest-only complete physical inventory snapshot, with explicit stale state and no partial or historical physical claim. |
| IR03 AI Credits & Usage | IW10 settled/reversed ledger units; no plan-price or provider-cost multiplication. |
| IR04 AI Processing Performance | IW5/IW10 processing outcomes, attempts, queue/processing time; canonical weighted reductions for timing and exact-window rate evidence where applicable. |
| IR05 Infrastructure Costs & Economics | IW10 reviewed immutable monthly cost pools, exact currency/provenance totals, pool count and last import; no estimated + provider-reported total, no claim of complete or paid expense. Cost coverage is global scope and separately shown. |

## Calculation, security and performance

- Shared history preview reuses IW5 bounded, version- and dimension-validated
  snapshot reads and previously shipped cohort gate. Stocks last closed day,
  additive flows complete disjoint days, ratios existing weighted or exact
  contracts. Equal adjacent comparison windows up to 92 days. No stale or
  missing delta. Signed net cash uses canonical IW9 pairing and the extracted
  IW5 additive reducer; relative change omitted if prior net is nonpositive.
- One explicit currency from the existing supported currency set for FN01,
  FN02, FN04 and IR05; other reports reject currency. No FX conversion.
  Reviewed cost records for currencies outside that set are not exposed by C.
- IR05 defaults to previous closed month; includes only fully contained
  calendar months in each equal-length comparison window (partial months
  excluded, so the prior window can have no complete month). Each month emits
  separate provider-reported and estimated evidence, including unavailable
  cells and reviewed zero; top-level evidence status denotes presence, not
  completeness. No cross-month or cross-provenance deltas; canonical cost
  grouping shared with IW10; one bounded grouped query, no allocation records.
- IR02 latest physical listing read is local stored data only, validated for
  complete asset coverage and nonnegative integer bytes/counts. Empty,
  incomplete, future, malformed or historical evidence is unavailable.
  A stale observation retains its evidence timestamp. Source storage read
  gate preserved. No provider calls or object keys. Plan labels resolved in
  one bounded query per window; historical plan pricing not reconstructed.
- No identity, raw provider reference, workspace-level allocation, payment
  instrument or recipient information leaves the preview. Run IDs only from
  permitted nonprotected snapshots. Preview isn't a transactionally frozen
  generation artifact; E must pin content, authorization, lineage and privacy
  policy and guard downloads/distribution. Older definition requests fail
  closed rather than silently executing new semantics.
- No request-time aggregation of transactional payments, subscriptions,
  gallery or AI tables. Cost grouping is over restricted reviewed monthly
  pools. Performance budgets and DB concurrency remain final acceptance work.

## Validation

Python compilation and isolated contract harness passed, including retained B
behavior, permissions, currency admission/isolation, signed cash, mismatched
capture, unverified billing guard and complete calendar month selection. It
uses real source reducers/registry/projection with framework/source doubles;
Django and database unavailable in execution shell. Added 10 new Django
integration tests with synthetic canonical snapshots, reviewed cost imports
and a physical-inventory source double. Owner local test run pending; no
browser/DB performance/migrations claim. No schema change.

    python manage.py check --settings=config.settings_test
    python manage.py makemigrations --check --dry-run --settings=config.settings_test
    python manage.py test apps.internal_ops.test_iw15_finance_resources apps.internal_ops.test_iw15_business apps.internal_ops.test_iw15_foundation apps.internal_ops.test_iw5_history apps.internal_ops.test_iw9_batch_c apps.internal_ops.test_iw9_batch_d apps.internal_ops.test_iw10_batch_e apps.internal_ops.test_iw10_batch_f --settings=config.settings_test --noinput

Await owner validation/approval before Batch D. Export, schedule,
distribution, library, premium UI and full CI remain deferred.

## Owner acceptance — 2026-12-17

Owner reported 88 tests passing in 47.582s, then explicitly authorized Batch D.
Exact local SHA, database backend, test labels and migration/system-check
output were not supplied. Batch C candidate `d61fa85ecee212186e89fb356b969c41e8e023f9`.
No broader CI or production claim.

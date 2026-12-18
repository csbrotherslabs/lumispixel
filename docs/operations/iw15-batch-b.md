# IW15.3 — Batch B: Executive, Growth & Customer Reporting

Base: IW15 Batch A candidate `d36713e7963827eb20d1d6a00b2eedd7a01010e7`;
dev `f7610027c83d65d122117fdb97f4808f7cba8574`. Owner reported 34/34
local tests passing (14.864s) and approved B. Same feature branch; no remote
CI, PR, merge, migration, production tracking, document generation or delivery.

## Report coverage and contracts

- Ten executive/growth definitions EX01–EX04 and GR01–GR06 now have a business
  preview facade. The registry retains 32 definitions, 25 with source mappings
  or a sanctioned adapter; seven remain pending. Only the ten B definitions
  are supported by the business facade. C/D mappings are not finished reports.
- Executive performance, monthly/quarterly business reviews, risk/exception
  evidence, acquisition, activation/onboarding, observed product engagement,
  retention/inactivity, current segmentation and marketplace provenance
  compose existing IW5/IW6/IW14 metrics. No cost/revenue proxy, paid churn,
  attribution or eligibility inference; revenue and paid subscription financial
  reporting remains for C. Undefined marketing/demand metrics remain unavailable.
- Expanded fixed definitions carry version 2; EX04 unchanged v1. Old request
  revisions cannot silently execute newer report scope. Full report and every
  metric/dependency require original capability; no grants added in B.
  GR05 adds explicit customer/segment capability and delegates to IW6's
  authorized, validated latest snapshot service, exposing only six fixed safe
  count fields (no identities, security fields or raw payload). Historical
  requests return unavailable and no prior comparison because there is no
  archival segmentation source. The latest observation is labelled separately
  from the closed period. Conservative new presentation policy: suppress all
  six related counts if the source population is under ten or any selected
  positive segment is under ten; do not expose population or observation
  timestamp in that case. Valid zero is measured only when otherwise safe.
  This is not a proof of anonymity; no exports activated.
- Default completed 30 days; monthly/quarterly review defaults to preceding
  complete UTC calendar month/quarter. Explicit <=92-day windows still
  configurable. Comparisons use immediately preceding equal-length complete
  days, not necessarily the previous named calendar period. Source evidence
  is bounded in chunks <=91 days; only authorized keys requested.
- Extracted existing IW5 loaded-row history reduction for shared use by legacy
  summarize and B. Stock last closed-day observation; additive flows only
  complete disjoint days; weighted ratio/timing only same-run component pairs
  with valid denominators, not mean of daily ratios; exact distinct and
  nonadditive percent use exact-period observation, no daily summation or
  unsupported inference. No new transactional aggregation. Missing daily flow
  coverage is unavailable (conservative, no exact fallback for additive flows).
  Measured zero, stale and unavailable distinct. Deltas only for measured
  comparable observations; percentage-point change for percent metrics and
  separate relative percent only with nonzero prior. Trend and summary retain
  contract definition/unit/kind/method, source version, oldest contributing
  observation, coverage, capture IDs for nonprotected values.
- IW14 cohort_summary remains the only linked-family release gate. No daily
  linked trends, suppressed coverage or run IDs; mismatched exact vs daily
  evidence unavailable. All comparison deltas blocked if either period is
  stale, unavailable or suppressed. Reauthorize after source reads. Preview
  data is observational and not an atomic frozen version; Batch E pins actual
  materialized content/version/lineage and rechecks permission plus privacy.
  No new public or internal route; existing sidebar remains disabled.

## Validation

Compiled changed Python files; dependency-light harness executed actual
registry, loaded history reducer, report projection and existing cohort gate
with framework/source doubles. Passed registry/dependencies, authorized and
denied reports, 92-day split, date presets, complete flow and comparison,
weighted ratio, exact-window distinct requirement, current-only segment
suppression and linked cohort suppression. This is not Django/DB runtime.
Added business integration module with synthetic canonical snapshots and
current segment evidence; updated A assertions for intentional definition
expansion without removing original privacy checks. Existing shared reducer
regression suite required. No Django in shell; owner must run:

    python manage.py check --settings=config.settings_test
    python manage.py makemigrations --check --dry-run --settings=config.settings_test
    python manage.py test apps.internal_ops.test_iw15_business apps.internal_ops.test_iw15_foundation apps.internal_ops.test_iw5_history apps.internal_ops.test_iw14_workspace apps.internal_ops.test_iw611_615_operations --settings=config.settings_test --noinput

No schema change; no runtime, PostgreSQL performance, or browser claim.
Full candidate benchmark and privacy differencing review remain pending.
Await owner acceptance and authorization of Batch C.

## Owner acceptance — 2026-12-17

Owner reported 58 tests passing in 42.290s, then explicitly authorized Batch C.
Exact local checkout SHA, test labels, database backend and system/migration
check output were not supplied; no broader runtime or CI claim is made.
Batch B candidate: `9c627f40b4ecb73824a4e7bb4aeeba56a19b4b6e`.

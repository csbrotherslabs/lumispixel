# IW10 Batch A — resource operations foundation

Baseline: faa3b602afba95ba2ba32ad1f1d004d03fcc43a5. No provider access, migrations,
new infrastructure or payment changes. IW5 registry and existing mutation services
remain authoritative.

## Contracts

The resource contract registry defines source, grain, units, capability, basis,
version and availability. Existing stock metrics remain stock; flows require
a defined period. Future evidence records must retain observation and billing
periods, coverage, freshness, source identity, exact amounts and policy versions.
An unavailable observation is null, not zero. Currency values require explicit
currency and provider-reported or estimated provenance; estimated allocations
are not direct measurements. Cross-currency totals are prohibited without an
explicit FX contract. Actual provider evidence and allocations must not be
double-counted. Expected commercial terms never establish collections.

## Boundaries

AI jobs, face indexing and semantic indexing are independent populations. Do not
sum unlike grains, infer credits from jobs, or expose raw errors, images, keys
or vectors. AI ledger and current-period balance remain existing projections;
cross-period credit reservations, ledger integrity and attempt fencing are Batch
B/C work. Logical gallery bytes, committed quota and provider physical bytes
are distinct. Original/derivative and upload/deletion reconciliation is Batch D.
Cost evidence ingestion, rate cards and allocation are Batch E; historical
publication, capacity and scoped profiles are Batch F. New costs are unavailable
until reliable evidence exists. No destructive storage controls.

## UI and access

Existing AI/storage overview URLs retain two bounded previews for compatibility
with IW3 and data projection tests; explicit sections query only their own data.
Workspace lists are ID-ordered (global capacity ranking is deferred to Batch D).
Existing credit approvals and execution remain unchanged. New infrastructure
cost read capability is explicit for Finance, Executive and superusers; it
does not grant resource mutation or widen AI/storage access. Evidence routes
reload the actor; templates never serialize arbitrary ORM metadata. Native
dialog evidence drawers have keyboard/close handling and a details fallback.

## Acceptance

Run focused Django tests: apps.internal_ops.test_iw10_batch_a,
apps.internal_ops.test_data_projection, apps.internal_ops.tests_resource_operations,
apps.internal_ops.test_module_access, apps.internal_ops.test_iw3_performance.
Check desktop and mobile routes, focus, drawer close, overflow, authorization and
independent section queries. CI and actual browser results remain required.

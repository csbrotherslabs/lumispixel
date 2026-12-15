# IW10 Batch E — infrastructure economics

No provider API integration, payment processing, production changes, seeded
rates or invented expenses. Closed calendar months only. Import a minimized
JSON manifest from reviewed provider statements/usage records. Explicit
operator attestation is required; the importer does not independently verify
documents or verify that service classifications partition a provider bill.
Use nonoverlapping net nonnegative service pools; negative credits, corrections
and supersession workflows require a reviewed future contract. Retain source
documents outside the app; only a digest of an opaque evidence reference and
reviewer ID are persisted. No raw invoice, account number or provider key.

Four models: monthly rate card, monthly cost record (one per provider/service/
currency/provenance), versioned allocation run, and workspace allocation shares.
Actual and estimated records can overlap and are never summed. Actual means
provider-reported and operator-attested, not audited, paid, or full coverage.
Rates match provider, service, currency, month and unit; estimates use exact
Decimal quantity × rate rounded to six major-unit decimal places. Zero is
distinct from missing. No conversion between currencies or units. Unit cost
requires positive matching-period quantity; current storage bytes and AI
credits are not cost denominators. Rates are reviewed monthly, not live prices.

Allocation of actual pools only: direct attribution to one workspace or
weighted using reviewed total and workspace quantities. Weight coverage may
be partial; floor shares to six decimal places and retain uncovered weight
and rounding residual as unallocated. One immutable version-1 run per pool.
No automatic allocation; no mutation or deletion from dashboard. Historical
workspace identifiers are numeric, not personal contact details. Pool costs
without a run remain unassigned. Run and share reconciliation are advisory
during concurrent imports. Plan attribution and historic commercial terms
integration belong in Batch F; collections and profitability remain unavailable.

Operator command (default dry-run, atomic rollback):
    python manage.py import_infrastructure_evidence reviewed.json --actor-id <active-superuser-id>
    python manage.py import_infrastructure_evidence reviewed.json --actor-id <active-superuser-id> --apply

No manifest is generated or imported by default. A manifest contains optional
arrays rates, costs, allocations; each row has provider, service, currency,
period (YYYY-MM), evidence_reference, attested=true. Rate rows add unit and
unit_rate. Cost rows add provenance, behavior (fixed/variable/mixed/unknown),
amount (reported only), optional quantity and unit (required for estimate).
Allocation rows add policy (direct/weighted), unit, total_weight and shares
(array of workspace_id and weight). Direct requires unit=workspace and exactly
one share of weight 1 and total 1. Example schema values in tests are synthetic
only. Amounts and quantities should be exact decimal strings. Unknown fields
and conflicting replays fail closed. Max 500 records per manifest, 8 MiB file,
10,000 shares per pool, batched validation/writes. No automatic scheduled imports.
Operator identity is explicitly selected at trusted CLI; not a web entitlement.
All pages retain INFRASTRUCTURE_COST_READ and GET only, keyset directories,
currency-separated summaries, and previous responsive acceptance thresholds.

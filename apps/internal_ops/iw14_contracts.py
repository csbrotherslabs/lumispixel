"""Pure IW14 metric definitions; no models imported by the registry."""
# New semantics only; existing registrations, subscription/revenue, AI and
# finance contracts are reused, not renamed or redefined.
GROWTH_ROWS = (
    ("observed_events", "Retained projected product events", "count", "flow",
     "Observed allowlisted creation events; not complete product behavior or active photographers."),
    ("observed_workspace_days", "Observed workspace activity days", "count", "flow",
     "Distinct workspace/day pairs with projected creation events; additive across disjoint days, not unique photographers."),
    ("activated_workspaces", "Activated photographer workspaces", "count", "flow",
     "First gallery and finalized upload within 14 days of owner workspace cohort entry; unavailable pending verified instrumentation and matured cohorts."),
    ("activation_rate", "Photographer activation rate", "percent", "flow",
     "Activated within 14 days divided by eligible mature workspace cohort; unavailable pending verified coverage."),
    ("active_workspaces_30d", "Active photographer workspaces (30 days)", "count", "stock",
     "Distinct eligible workspaces with meaningful successful actions in prior 30 closed UTC days; unavailable pending complete evidence."),
    ("paid_conversion_rate", "Paid conversion rate (30 days)", "percent", "flow",
     "Mature owner cohort with first verified paid entitlement within 30 days; unavailable pending paid lifecycle evidence."),
    ("activity_retention_rate", "Activity retention rate", "percent", "flow",
     "Activated cohort observed through days 30–59 with qualifying activity in that interval; unavailable pending complete evidence."),
    ("activation_cohort_size", "Eligible mature activation cohort", "count", "flow",
     "Retained owner workspaces with reconciled 14-day activation evidence; isolated synthetic coverage only until rollout approval."),
    ("observed_signup_workspaces", "Observed new photographer signup workspaces", "count", "flow", "Retained projected signup workspace entries, not marketing attribution."),
    ("observed_enabled_workspaces", "Observed existing accounts enabling workspaces", "count", "flow", "Retained projected existing account workspace entries, not registrations."),
    ("observed_email_verifications", "Observed photographer owner email verifications", "count", "flow", "Retained projected verification transitions for existing workspaces."),
    ("observed_onboarding_completions", "Observed photographer onboarding completions", "count", "flow", "Retained projected first setup completions, not full cohort conversion."),
    ("observed_finalized_uploads", "Observed finalized image uploads", "count", "flow", "Retained projected completed photo uploads, not parts or attempts."),
    ("observed_gallery_workspaces", "Observed gallery creation workspaces", "count", "flow", "Distinct workspaces creating galleries in the exact reporting window; not additive."),
    ("observed_upload_workspaces", "Observed upload workspaces", "count", "flow", "Distinct workspaces finalizing uploads in the exact reporting window; not additive."),
    ("observed_crm_workspaces", "Observed CRM creation workspaces", "count", "flow", "Distinct workspaces creating leads or clients in the exact reporting window; not additive."),
    ("observed_active_workspaces_30d", "Observed active workspaces (30 days)", "count", "stock", "Distinct retained workspaces with gallery creation, uploads or CRM creation in prior 30 closed UTC days; not full activity coverage."),
    ("retention_cohort_size", "Mature activated retention cohort", "count", "flow", "Activated retained owner cohort observed through day 59; synthetic coverage only."),
    ("retained_workspaces", "Retained activated workspaces", "count", "flow", "Activated owners with at least one reconciled qualifying action in entry-relative days 30–59."),
    ("observed_inactive_workspaces_30d", "Previously active workspaces without recent activity", "count", "stock", "Previously active in days -60 to -31, no qualifying activity in days -30 to -1; synthetic coverage only; not churn."),
    ("observed_owner_onboarding_attention", "Owner accounts needing onboarding review", "count", "stock", "Current owner subset of IW6 account onboarding incomplete 7+ days; not a health score."),
    ("observed_marketplace_bookings", "Observed client-origin marketplace bookings", "count", "flow", "Retained owner-consistent client-origin platform provenance created in period; not all CRM bookings."),
    ("observed_marketplace_acknowledgements", "Observed marketplace acknowledgements", "count", "flow", "Retained owner-consistent client-origin provenance acknowledged in period; not confirmed or paid bookings."),
    ("observed_marketplace_booking_workspaces", "Observed marketplace booking workspaces", "count", "flow", "Distinct owner workspaces with retained client-origin booking provenance created in exact window."),
    ("marketplace_eligible_supply", "Eligible marketplace supply", "count", "stock", "Unavailable until current public eligibility predicate is certified."),
    ("marketplace_search_conversion_rate", "Marketplace search conversion", "percent", "flow", "Unavailable without eligible demand sessions and attributed conversion evidence."),
    ("marketplace_liquidity_rate", "Marketplace liquidity", "percent", "flow", "Unavailable without eligible demand sessions and attributed acknowledgement evidence."),
    ("attributed_registrations", "Attributed registrations", "count", "flow", "Unavailable without consent-safe first-party touch and registration linkage coverage."),
    ("attributed_activations", "Attributed activations", "count", "flow", "Unavailable without complete touch and matured activation linkage."),
)
GROWTH_KEYS = tuple("growth." + row[0] for row in GROWTH_ROWS)

EXACT_WINDOW_KEYS = frozenset(("growth.observed_gallery_workspaces", "growth.observed_upload_workspaces", "growth.observed_crm_workspaces", "growth.observed_marketplace_booking_workspaces"))

# Financial strategy keys retain the existing superuser-only finance boundary.
MARKETING_FINANCE_ROWS = (
    ("marketing_spend", "Verified platform marketing spend", "currency", "flow", "Unavailable until platform-owned source ledger and reconciliation are authorized."),
    ("customer_acquisition_cost", "Paid customer acquisition cost", "currency", "flow", "Unavailable without aligned verified acquisition spend and new paid owner cohorts."),
    ("customer_lifetime_value", "Realized customer lifetime contribution", "currency", "flow", "Unavailable without mature paid owner cohort and verified net contribution history."),
    ("cost_per_registration", "Cost per attributed registration", "currency", "flow", "Unavailable without verified spend and attributed registrations in an aligned window."),
    ("cost_per_activation", "Cost per attributed activation", "currency", "flow", "Unavailable without verified spend and attributed mature activations in an aligned window."),
)
MARKETING_FINANCE_KEYS = tuple("finance."+row[0] for row in MARKETING_FINANCE_ROWS)

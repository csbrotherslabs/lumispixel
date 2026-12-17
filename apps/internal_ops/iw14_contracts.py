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
)
GROWTH_KEYS = tuple("growth." + row[0] for row in GROWTH_ROWS)

EXACT_WINDOW_KEYS = frozenset(("growth.observed_gallery_workspaces", "growth.observed_upload_workspaces", "growth.observed_crm_workspaces"))

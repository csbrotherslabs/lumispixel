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
)
GROWTH_KEYS = tuple("growth." + row[0] for row in GROWTH_ROWS)

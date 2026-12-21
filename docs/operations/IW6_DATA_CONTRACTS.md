# IW6 data contracts (proposed)
| Grain | Source | Constraint |
|---|---|---|
| Account | accounts.User | UUID; preserve IW5 existing population |
| Profile | ClientProfile / PhotographerProfile | overlapping classifications |
| Membership | dashboard.StudioMembership | consistent studio role; distinguish invited, active, suspended and historical |
| CRM | clients.Client / Lead | not platform registration |
| Booking | clients.ClientSession | booking event_kind; marketplace extension not additive |
| Website | PhotographerWebsiteProfile publication snapshot | public eligibility separate; project metadata only |
| Subscription | billing.Subscription / PlanAllowance | current state; no invented payment history |
| Storage | consistent Gallery.storage_used | logical gallery bytes, not physical provider usage |
| AI | AIUsagePeriod / AIUsageAccount | existing persisted balance only; no provisioning |
| Support | visible_tickets | scoped counts and drilldown |
| Audit | visible_audit_events / known contracts | no raw metadata |
| Engagement | validated actor/time evidence | account versus workspace; unknown if insufficient |
Use measured zero, unavailable, not applicable, not provisioned and unauthorized as distinct states. Never expose private photos, biometrics, authentication secrets or payment credentials. Proposed segments: new 30d, stalled onboarding 7d, engagement 30/60d, finite resource warning 80%, critical 95%; validate before activation. No churn ML.

See IW6_03_01_IDENTITY_CONTRACTS.md for detailed identity grain, proposed operational population and legacy compatibility. This does not activate new definitions.

# IW6.1 — Discovery and architectural audit
Pinned dev: 7de5dfef9437d059974a2a85a8218fd4eb75cc26. Owner reports discovery regressions passed; final 38 tests in 41.326s. Other counts not supplied. No production authorization.
## Findings
- Existing customer routes customers/ and customers/<uuid>/ use profile-based population, bounded keyset pagination, per-request global counts and broad joined icontains search. Studio-only users excluded. IW5 intelligence_customers imports this population: preserve existing versioned metric semantics.
- User UUID is identity; ClientProfile and PhotographerProfile are optional one-to-one profiles; dashboard.StudioMembership is nullable-user, multi-studio relationship, distinct from ownership. CRM Client.user nullable; CRM contacts and leads are not registrations.
- clients.ClientSession is canonical ordinary booking (event_kind booking vs consultation); marketplace.PlatformBooking extends it one-to-one; mini-session reservations separate until reconciled.
- Photographer invoices/payments/refunds/credits are not LumisPixel subscription revenue. billing.Subscription is current one-to-one state, not complete history.
- Website publication snapshot accounts.PhotographerWebsiteProfile.theme_content["_published_website"], with public route eligibility in photographers/publishing.py.
- Reuse tenant_integrity.consistent, support scopes, audit projections, IW2 capabilities, IW4 components, IW5 snapshots. Never provision resources on read.
- Existing customer support contact visibility is intentional (test_data_projection). Resource fields require explicit policy; no hidden-field search oracle.
- Restricted accounts can log in; account restriction approvals are review-only. Suspension/session/API/public-link effects unproven. Do not enable lifecycle mutations before cross-platform enforcement review.
## Roadmap
IW6.2 baseline; .3 identity; .4 authorization; .5 command center; .6 directory; .7 Customer 360; .8 photographer directory; .9 Photographer 360; .10 lifecycle; .11 segments; .12 governance; .13 integration; .14 browser; .15 security/concurrency/scale; .16 handoff.
## Open decisions
Population treatment of historical memberships and employees, exact specialist field grants, notes retention, action transition/approval rules, engagement source coverage and thresholds. User approval to begin baseline is not blanket approval of these decisions. No permanent deletion, impersonation or production scheduling.

# HP2 — Shared compact premium marketing navigation

The shared base template selects the premium navbar by resolved marketing route
using the `premium_navigation` template tag. Home, Products, Solutions, Business
Hub, Pricing, Resources, Company, their subpages and linked product marketing
pages use the same component for both visitors and signed-in users. Account
pages, workspace pages, private gallery links, onboarding and private support
tickets retain their existing layouts. Premium navigation tokens are scoped
to the navbar on inner marketing pages; HP1 homepage sections remain opt-in.

The desktop bar targets 76 CSS px, and the compact mobile bar 68 CSS px. The
existing logo asset uses a bounded 44px height and the legacy cropped logo
ratio rather than its natural canvas height. The shared header never uses the
legacy scroll-to-hide behavior. Overview links remain ordinary links, with
separate native details/summary disclosures for the five mega menus.
The active parent is marked from the resolved route, with aria-current="page"
only for exact destinations.

Signed-in marketing visitors have a notification button and a native account
disclosure containing the existing authorized workspace selector, profile,
workspace settings, help center and CSRF-protected POST sign-out. Workspace
authorization and notification APIs are unchanged. The workspace selector is
inside the account disclosure so the desktop bar stays compact.

## Verification

Run `python manage.py test apps.core.tests.MarketingBehaviorTests`.
Verify the homepage and each marketing overview/deep link at 1440, 1280,
1024, 768, 390 and 320px. Measure closed bar height in DevTools, check the
logo and top-of-page content clearance, open each mega menu, test keyboard and
touch navigation, resize with an open menu, and test no-JS links.
Sign in and verify workspace switching, notification drawer focus restoration,
account settings and sign-out. Confirm actual workspace and private-gallery
navigation is unchanged. Browser and Django runtime validation must be run
locally or in CI.


## HP3.2 — Shared public signup action and navigation coverage

The same premium navbar now also covers public sign-in, Get Started,
account creation and account recovery/verification routes. The account-choice
page no longer includes its dormant second header. Public product and
client-facing marketing pages remain part of the shared shell, while actual
client portals, private galleries, studio/professional workspaces, account
settings, onboarding, internal operations, private tickets, and separately
branded photographer sites and booking flows remain isolated. Error templates
without a resolved public route retain their safe legacy fallback.

A public-shell marker loads one signup stylesheet after page-specific styles.
It uses champagne #d6b77c with dark ink #211d1a and distinct hover/active states
for links to Get Started and account signup, including legacy buttons, the
premium hero/navbar, mobile and pricing actions. The dynamic homepage Free
plan marker also uses the shared style without changing its destination.
Other button actions and semantic status colors remain unchanged. If account
entry URLs change, update the shared selectors and associated tests.

## HP3.3 — Red public conversion actions

The shared public action palette now matches the existing desktop Explore AI
 tools button: red #d00000, white text, #b90000 hover and #a60000 pressed.
Get Started/Start Free and signup actions retain their shared styling, and
Find My Photos and Find a Photographer button variants use the same palette.
Discovery selectors are restricted to CTA classes or an explicit marker;
ordinary mega-menu destinations, fallback navigation and sample profile
links keep their existing treatment. The public shell boundary, navbar
layout and private workspace styles are unchanged.

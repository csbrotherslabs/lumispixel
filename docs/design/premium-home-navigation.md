# HP2 — Shared compact premium marketing navigation

The shared base template selects the premium navbar by resolved marketing route
using the `premium_navigation` template tag. Home, Products, Solutions, Business
Hub, Pricing, Resources, Company, their subpages and linked product marketing
pages use the same component for both visitors and signed-in users. Account
pages, workspace pages, private gallery links, onboarding and private support
tickets retain their existing layouts. Premium navigation tokens are scoped
to the navbar on inner marketing pages; HP1 homepage sections remain opt-in.

The desktop bar targets 64 CSS px, and the compact mobile bar 60 CSS px. The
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

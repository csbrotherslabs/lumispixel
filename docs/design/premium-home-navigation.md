# HP2 — Premium homepage navigation

The anonymous homepage opts into a single responsive navigation tree via the
`public_navigation` template block. Signed-in homepage visitors and all other
public pages retain the existing navbar, workspace switcher, notification
drawer and account controls. No URLs, permissions, database or legacy JS are changed.

The navigation keeps the seven existing overview links (Home, Products,
Solutions, Business Hub, Pricing, Resources, Company). Five categories have
separate native details/summary disclosures, so the overview link remains a
normal link and keyboard and touch users can open the panel independently.
All destinations use named Django URLs. AI marketing destinations are not
presented as completed capabilities.

Above 1279px the panel is an anchored, four-column ivory surface with editorial
copy, grouped links and a dark featured action. At smaller widths the same
markup becomes a scrollable navigation area with expandable groups. JavaScript
coordinates one open panel, outside clicks, focus leaving the header, Escape,
and breakpoint transitions; without JavaScript the links and native disclosures
remain available. The header stays visible when enhanced, avoiding the legacy
scroll-to-hide behavior while a menu is open.

## Verification

Run `python manage.py test apps.core.tests.MarketingBehaviorTests`.
Manually verify at 1440, 1280, 1024, 768, 390 and 320px: open each panel, follow
overview and deep links, toggle mobile Menu/Close, use Tab/Shift+Tab and Enter
or Space on disclosure summaries, Escape twice on mobile, click outside,
resize with a panel open, scroll and verify no clipping or overflow. Disable
JavaScript and check links and native disclosures. Check the signed-in homepage,
workspace selector, notifications and account settings as regression cases.

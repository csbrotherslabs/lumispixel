# HP4 — Platform showcase

The shared homepage showcase sits immediately below the cinematic hero,
before the existing mobile/desktop-specific content. It is a responsive,
clearly labeled illustrative workspace preview, not an authenticated dashboard
or a live account. The six module selectors show example workflows for
overview, clients/leads, bookings, galleries, contracts/invoices and team/
automation. Sample records are static; no private data, new endpoints,
invented performance metrics or external libraries are involved. Links lead
to existing marketing destinations. Native buttons expose pressed state,
keyboard ArrowLeft/Right/Home/End navigation and announcements; no-JS users
retain the overview and direct product links. The duplicate mobile intro and
business preview are retired; remaining mobile sections are preserved.

Hero story one now places Start Free and Find My Photos side by side, followed
by Explore the Platform. On mobile, the first two use equal-width columns and
the exploration link occupies its own row. Signed-in users do not see Start Free.

## Verification
Run python manage.py check and python manage.py test apps.core.tests.
With LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E=1 run
python manage.py test apps.core.test_cinematic_hero_browser.
Inspect the first hero and all modules at 1920, 1440, 1024, 768, 390 and 320px.
Verify all links, mobile section visibility and no-JS behavior. Visual and
runtime validation remain required.

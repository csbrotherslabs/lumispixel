# HP6 — End-to-end workflow storytelling

The shared public homepage journey follows a fictional lakeside wedding project
through Inquiry, Booking, Contracts, Capture, Refine, Deliver and Payments.
Every chapter presents a relevant existing wedding photograph, an explicitly
illustrative record, an explanation of the photographer's work, and an actual
marketing destination. Payments and deposits can occur earlier; the chapters
are a storytelling sequence, not a required order of application operations.
Capture happens with the photographer's camera; AI-assisted culling/editing
remain planned, not available in production.

The component follows HP5 on both desktop and mobile and replaces the legacy
desktop feature carousel, five-step gallery flow and mobile workflow rail.
No private records, live data, new routes, external libraries or migrations.
Static image references retain Django storage fingerprinting. The remaining
legacy image-mapping script only handles pricing.

JS enhances native links into chapter selection, with keyboard controls,
previous/next bounds, next-chapter links, a positional indicator and live
announcements. Without JS all seven chapters and their links remain visible.
The overview, intelligence and hero components are unchanged.

Verification: python manage.py check; python manage.py test apps.core.tests.
Set LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E=1 and run
python manage.py test apps.core.test_cinematic_hero_browser.
Inspect photos, text, actions, navigation, focus and mobile wrapping. The
GitHub editing environment does not execute local Django/browser tests.

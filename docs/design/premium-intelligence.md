# HP5 — LumisPixel Intelligence

A single dark editorial section after the shared platform showcase replaces the
previous separate desktop and mobile AI/photo-discovery demos. The showcase
intro sentence was removed at the user's request.

Face discovery and semantic search are marked In development, based on the
existing visual_search endpoints and the release gates documented in
SELFIE_SEARCH_DESIGN.md, CONSENTED_CALIBRATION_READINESS.md and
SEMANTIC_REAL_PHOTO_VERIFICATION.md. These docs do not establish deployed
production readiness. Culling and editing assistance are marked Planned, in
line with the marketing capability roadmap. The preview never implies that
private gallery existence is exposed by selfie search. No actual biometric
processing, uploads, queries, private data or model inference are performed.

Four user-controlled modules provide example reference/gallery images,
curated semantic search results, a six-photo selectable review contact sheet
and an adjustable before/after comparison using existing assets. All samples
are labeled as illustrations. The public tools CTA matches the existing red
conversion palette. Real marketing routes remain available without JS.
No new dependencies, migrations, backend endpoints or feature-flag changes.

Validation: python manage.py check; python manage.py test apps.core.tests.
With LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E=1, run
python manage.py test apps.core.test_cinematic_hero_browser.
Inspect each panel at desktop/tablet/mobile widths and review the image crops,
focus states, small text contrast, and next section spacing. Tests were added,
not executed in the GitHub editing environment.

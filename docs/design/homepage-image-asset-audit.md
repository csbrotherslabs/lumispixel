# HP6.1 — Homepage image asset audit

Audited the HP1–HP6 homepage at b8943534 against the complete recursive Git
tree (not truncated). The direct template inventory and legacy pricing mapping
contained 47 distinct image paths. Two missing names affected three locations:

- Platform galleries: wedding-bride-closeup-veil-portrait.webp ->
  bride-closeup-veil-portrait.webp.
- Intelligence sunset results and journey delivery: wedding-couple-sunset-lake-overlook.webp ->
  wedding-sunset-lake-overlook.webp.

Both corrected names already exist in static/img/photographers/gallery/.
The pricing preview now references its intended images via Django static tags
rather than rewriting src attributes to hardcoded /static/ paths. The legacy
homepage_gallery_mapping.js include is removed; the file is retained.

The direct rendered template inventory now has 43 distinct image paths:
47 original audited paths minus two replaced filename aliases and two
superseded pricing placeholders. Static finder and Pillow decoding tests check
all literal image paths in the shared homepage templates, including hidden
chapters and responsive sources. The opt-in browser test exercises every
interactive chapter and semantic query at desktop and mobile widths, checks
visible image completion and naturalWidth, and reports the failing URL.

Repository path and nonempty blob checks do not prove decoding, browser
visibility, static storage configuration or deployed CDN availability.
Run the new tests locally before HP7:

    python manage.py test apps.core.test_homepage_image_assets
    python manage.py test apps.core.test_cinematic_hero_browser

Set LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E=1 for the browser suite.

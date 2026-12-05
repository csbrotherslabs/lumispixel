# HP7 — Interactive gallery showroom

A single responsive public homepage component follows the HP6 journey. The
four design names and identifiers match Gallery.design_template (Standard
Filterable, Story, Masonry, Cinematic). Existing design preview images are
shown in the layout selector. The sample collection is an illustrative
marketing implementation, not the actual private gallery renderer.

Eight existing wedding photographs are shared by all four layouts. The
standard grid, editorial story sequence, masonry columns and dark cinematic
layout visibly change without re-fetching a private gallery. Album filters,
temporary favorites and a native dialog photo viewer (with previous/next,
Escape and keyboard arrows) demonstrate the client experience. The selected
filter and favorites remain when changing designs. No upload, account data,
purchase, permission changes, network API or persistence is implemented.
Without JavaScript the standard sample and all four preview thumbnails remain
visible, and each photo links to its original static image.

HP6.1 static-file inventory includes the new template. All new paths were
checked against the recursive Git tree before commit. The existing public
gallery marketing route and signup CTA remain available. No migrations,
dependencies or changes to actual gallery design rendering.

Run python manage.py check; python manage.py test apps.core.tests
apps.core.test_homepage_image_assets. Set LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E=1
and run python manage.py test apps.core.test_cinematic_hero_browser.
Visually review all four layouts, filter/favorite combinations, keyboard
focus, photo viewer and responsive image crops. Runtime validation pending.

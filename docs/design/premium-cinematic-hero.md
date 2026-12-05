# HP3 — Cinematic hero

The homepage replaces the legacy Swiper hero with an isolated HP1-token-based
editorial stage and a numbered story rail. The four stories preserve the
platform, clients, photographers and marketplace audiences. The opening story
is deterministic, with no automatic rotation; previous/next and direct story
buttons permit deliberate exploration. Keyboard arrows/Home/End work within
the story controls, and a live region announces changes. Reduced-motion users
receive no reveal animation. The non-JS fallback retains the opening story and
four direct audience links.

The desktop stage uses the existing wide photography assets, a dark gradient
and unboxed editorial copy. Mobile uses the existing portrait assets and a
separate in-flow copy area for readability. The shared HP2 navbar height
variable controls the fixed-header clearance. The mobile editorial body
retains its existing breakpoint and avoids rendering the duplicate desktop
sections on small screens.

Responsive picture elements use Django static URLs; the opening image is
eager/high priority and the remaining images are inert templates until selected.
No new photography, JS dependency, database schema, or URL endpoints. Upcoming
AI capabilities remain explicitly labeled. No autoplay or fake metrics.

## Verification

Run `python manage.py check` and `python manage.py test apps.core.tests`.
For Chromium acceptance, install the existing Playwright browser if needed,
set `LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E=1`, and run
`python manage.py test apps.core.test_cinematic_hero_browser`.
Manually inspect the photographs/crops at 1920, 1440, 1024, 768, 390 and 320px,
verify all four stories, CTA destinations, keyboard and no-JS behavior,
and check the navbar and next section. Browser and Django runtime results
are not implied by the Git commit.

## HP3.1 — Softer photographic overlay

The desktop/tablet veil now uses 78% opacity at the far left instead of 98%,
with a softer falloff across the copy area and a lighter bottom fade (38%
instead of 62%). Desktop/tablet copy receives a subtle text shadow to support
legibility. The mobile portrait layout, photography, story controls and CTAs
are unchanged. Visually check all four photographs at desktop/tablet widths,
particularly the small roadmap text and champagne headings against bright
image areas; adjust individual story contrast if necessary.

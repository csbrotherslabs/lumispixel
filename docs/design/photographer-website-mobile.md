# Photographer websites — mobile layout refinement

Base: verified dev `50c7e9c10a3ac701120d52d123a3e6ed3b0f7d44` (PR #1210).
Branch: `feature/photographer-website-mobile-responsive`. Owner approved the
mobile design on 2026-12-21 CST before the planned dev-to-main release.

## Scope and contracts
- Frame, Narrative, Panorama, Monograph, Collective and Atelier all use
  `photographers/theme_previews/showcase.html` for demos and published sites.
  Add a final shared responsive CSS layer; retain theme colors, type identities,
  section visibility/order, configured link destinations and publication rules.
- Native details/summary section navigation works without JS. With JS, selecting
  a link closes the disclosure; Escape closes and restores summary focus.
  Desktop navigation is retained. Panorama's existing 1100px desktop-nav cutoff
  receives its own mobile navigation rule.
- At <=600px the hero photograph and body occupy separate areas; contain
  preserves composition instead of cutting off people. Frame carousel controls
  have larger tap areas. The service grid, portfolio, team, review cards,
  equipment, film, contact and footer use shorter responsive spacing.
  Preview toolbar is no longer sticky on small screens.
- Marketing website theme rail uses complete-card snap stops; other marketing
  rails and the desktop grid remain unchanged. Lazy-load and async-decode demo
  portfolio, about, team and reviewer imagery. Existing URLs/authorization and
  storage pipeline retained; no new responsive derivatives or signed srcset
  variants introduced. Published reviews retain their verified pagination rather
  than changing their data contract. No schema changes, env changes or deployment.
- Contact is the existing configured mail/phone/booking route, not a new form.

## Validation
Source checks in connector scratch: Python compile of both changed test modules,
Node --check of theme_showcase.js, CSS delimiter and common-template contract
checks passed. Chromium launch attempted with /usr/bin/chromium but executable
/usr/lib/chromium/chromium missing; no browser pass claimed. Django is not
installed in this scratch environment; real app tests pending.

New cases in existing browser acceptance cover all six demos at 320/375/390/430,
768 and 1440px, page width, hero containment, menu open/close/keyboard/focus and
contact anchors, and a 320px no-JS navigation test. Publication regression checks
shared stylesheet and disclosure without a fictional banner. Published site
visual acceptance and actual mobile photographs/contrast remain to be checked
by owner. Run existing required CI after visual review/authorization; no PR
or merge at this stage. Revert feature commit to undo; no data migration.

## Second mobile refinement — 2026-12-22 CST

Owner requested a lighter, less text-heavy phone layout following a review of
the first mobile pass. Implemented across the same six shared themes at
600px and below: compact fictional-preview disclosure, shorter section spacing,
removal of redundant sample eyebrows/introductions and metadata, a clearer
hero action, native expandable demo service descriptions, retained portfolio
project names, contained 16:9 film player and caption, compact review/rating
presentation with only the active slide participating in layout, and a single
row of three demonstration metrics. The desktop copy and layouts are retained.
Published sites keep photographer-authored introductions, descriptions,
verified ratings/reviews, booking/contact links and section order; only
duplicated brand labels are suppressed on phones (except Panorama's hero,
where the header carries platform attribution).

Regression coverage extends the six-width/six-theme browser matrix and adds a
no-JS service-disclosure case and a published authored-introduction assertion.
Python compile and structural CSS/shared-template checks passed in scratch.
Django and a runnable Chromium binary are not available here; application and
visual browser validation remain pending, including the owner's mobile review.
No new schema, settings, media assets, or deployment changes. No PR or
discretionary CI; remain on the existing feature branch until owner acceptance.

## Third mobile refinement — preview toolbar (2026-12-22 CST)

Owner approved a single-row marketing demo toolbar across all six themes at
600px and below: left chevron and Themes link, exactly centered theme name,
right Demo badge, dark background and subtle bottom border. The generic
main.css mobile flex-direction was column; the scoped marketing toolbar now
uses explicit equal outer grid tracks and a separate centered title track.
Target 56px height with a 44px keyboard-accessible link, unchanged destination
and accessible link name. Non-sticky; desktop/tablet disclosure and onboarding,
custom previews and published websites remain unchanged. Existing browser
matrix now asserts grid placement, no overlap, center alignment, height,
focus, actual navigation destination and desktop labels for each theme.
Python compilation and structural template/link/CSS checks passed; Django
and runnable Chromium are unavailable here, so rendered browser acceptance
remains pending. No migrations, settings, PR, discretionary CI or deployment.

## PR #1211 browser CI correction — 2026-12-22 CST

Owner-provided Chromium output from candidate 8f94ff16 reported seven
intermittent 7–8px toolbar vertical-center mismatches and two deterministic
theme picker rail alignment failures in a 48-test run. The CSS rail override
had changed the existing natural-height alignment from start to stretch;
restore start while retaining full-card snap width and mandatory snapping.

Toolbar CSS and approved appearance are unchanged. The test previously read
four viewport-relative bounding boxes in separate browser calls after
navigation to #contact. The intermittent differences are consistent with
scroll anchoring/layout changes between samples. Measure all four rectangles
in a single synchronous DOM evaluation before testing anchor navigation;
retain one-pixel center tolerances, non-overlap, 56–58px height, 44px tap
target, visible labels and link/focus assertions. Add computed center and
theme rail snap assertions. Python compilation, CSS contract checks and
a synthetic Node geometry helper check pass. Actual Chromium and Django
execution remain pending in required CI; scratch lacks Django and a runnable
Chromium executable. No weakening of acceptance thresholds or CI gates.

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

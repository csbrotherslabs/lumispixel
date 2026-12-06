# HP11 — Public homepage accessibility and responsive review

Scope: premium homepage sections, shared public header/footer, public pricing, and shared public shell. Private workspaces and legacy page interiors are not certified by this review.

## Findings and remediation

- Fixed header could cover focused links: scroll padding and targeted focus recovery for public main/footer controls.
- Current primary navigation relied on color: underline added.
- Legacy decorative WOW effects and preloader did not consistently respect reduced motion: public preference handling and stylesheet overrides.
- Public content without JavaScript: reveal effects cannot leave content hidden; existing no-script preloader fallback remains.
- Back-to-top link lacked accessible name: named; decorative pointer and icon excluded from accessibility tree.
- Gallery viewer keyboard arrows could disable the focused control: focus recovery and polite photo-position announcement.
- Pricing selection announced only frequency: live summary now includes configured plan prices.
- Forced-colors focus and selection affordances: explicit system-color indicators.

Existing controls use native disclosure/dialog elements, pressed-state buttons, labelled sections, user-initiated stories and sample-only interactions. This review preserves those mechanisms and existing public conversion routes.

## Verification gate

Run the Django marketing, image and pricing tests plus the opt-in Chromium homepage suite. HP11 extends coverage across 320, 667 landscape, 768, 1024, 1279, 1280, and 1440 CSS pixel viewports for homepage and pricing. It checks document/section reflow, navigation menu/Escape, focus, reduced-motion preloader, viewer and pricing announcements.

Manual checks still required before release: keyboard-only traversal including signed-in account menu; browser zoom to 200% and reflow equivalent to 400%; real iOS Safari and Android Chrome; NVDA/VoiceOver navigation and announcements; actual text contrast over hero photographs; forced colors; landscape and short-height scrolling; page-specific accessibility on legacy public pages. Record browser/AT version and any failures. No WCAG conformance claim is made on the basis of static inspection or Chromium tests alone.

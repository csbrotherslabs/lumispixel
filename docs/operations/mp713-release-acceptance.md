# MP7.13 — Final QA and release readiness

Candidate starts from 3706fccf4b9dc5ecbf4d7de5c4d58be193bd7196. Draft PR #1179 targets dev. No deployment or merge is authorized by this validation commit.

## Automated gates
1. Source inventory and architecture: python scripts/audit_email_branding.py; python scripts/check_email_architecture.py.
2. Targeted formatting, password recovery, gallery, invoice, receipt, team and support tests (P2 email notification gate). Existing lifecycle, encryption and provider tests remain required.
3. Django system checks, migration drift, static collection, full SQLite and PostgreSQL regression.
4. Explicit opt-in homepage Playwright suite, no skipped cases, and existing private gallery/workspace browser suites. Review assertions against approved mobile design; do not suppress genuine defects.

## Manual acceptance
Review all public pages at desktop and mobile widths, carousel swipe and keyboard behavior, CTA and anchor destinations, public recovery and onboarding, all identified email MIME pairs, email clients (Gmail, Outlook, Apple Mail), and approved synthetic-recipient Brevo delivery evidence. Test transport uses in-memory SMTP backend and synthetic keys; do not run tests against customer databases or send live emails.

Record failures and correct them on the feature branch; rerun relevant tests and full gates on the final candidate. Keep PR draft until final acceptance; separate authorization for merge and deployment.

## MP7.13.5.2 — Public CSS isolation

Existing lean-assets routes now load public_foundation.css and direct font/icon stylesheets instead of main.css and its transitive legacy dependencies. Existing page styles, route list, JavaScript, design tokens and authenticated navigation remain in place. Non-lean routes (including Get Started and account entry) retain the original pipeline until explicitly migrated. Font and icon payload optimization, production compression and page-specific asset trimming are separate phases.

Acceptance: rerun core and account-entry regressions, the complete opt-in browser suite (no skips), and manually compare desktop/mobile visuals and authenticated navigation. Collect fresh mobile and desktop Lighthouse reports under equivalent conditions. Source size reductions are not measured performance gains. No deployment until acceptance.

## MP7.13.5.3 — Account-entry script isolation

All account-entry routes use native public navigation, back-to-top and alert scripts without the generic preloader or legacy plugin initialization. Get Started and the four recovery views also use the public CSS foundation. Login, signup, verification and placeholder markup retain legacy CSS until separately migrated. Password controls remain deferred on applicable routes. Desktop login retains its Swiper configuration through a dedicated initializer, no initial mobile Swiper request, and a scrollable desktop fallback. Backend auth, CSRF, next, reset, verification and workspace logic is unchanged.

Acceptance: rerun core and accounts regressions, targeted account-entry browser method and complete opt-in browser suite. Manually inspect signed-in entry and invalid recovery/verification links, and repeat Lighthouse audits. No release before validation.

## MP7.13.5.4 — Font and icon isolation

Lean CSS routes self-host Sora, Playfair Display and DM Sans variable WOFF2 with upstream unicode ranges, OFL licenses and two Latin normal preloads. Anonymous lean routes use original Bootstrap Icons v1.11.2 SVG paths as CSS masks. Authenticated and legacy routes keep the full icon stylesheet. The native shell loads the original icon stylesheet if a future dynamic glyph or unsupported mask is detected. Two previously undefined bi-aperture references are replaced with bi-camera2. Verify visual typography, no-script, authenticated navigation, manifest collectstatic, icon coverage and Lighthouse before release. No measured performance claim until retest.

## MP7.13.5.5 — Backend rendering and query budgets

Premium public routes without pricing no longer load the billing catalog; the homepage and pricing page retain live, uncached plan/price/allowance/entitlement reads (four bounded queries with seeded plans). Legacy/non-premium context behavior remains unchanged. Related catalog rows are filtered in SQL. Removed dead hardcoded pricing view context. Get Started avoids creating an empty default-flow session and repeated identical auth-flow values no longer mark a session modified. Safe next validation, explicit intent, clearing old state and verification behavior remain intact. Studio enumeration reuses already-selected active membership rows with the same shared authorization checks as explicit access resolution, removing per-studio repeat queries; no cross-request permission cache. Actual request timings and query budgets require local PostgreSQL execution.

Run: python manage.py test apps.core.test_public_rendering_performance apps.core.tests_pricing_sync apps.core.tests apps.accounts --verbosity 2. Then run the relevant dashboard authorization regressions and the opt-in full browser suite before release. Do not treat query budgets as measured TTFB or cache personalized HTML.

## MP7.13.5.6 — Responsive public assets and LCP

Run python manage.py build_public_responsive_assets --apply, then python manage.py build_public_responsive_assets --check before collectstatic. This writes only static/img/public-responsive/ derivatives and metadata; original photography stays unchanged. CI builds/checks derivatives before browser and static deployment gates. Production release must generate them before collectstatic or include the generated directory in the release checkout. Missing build output gracefully uses original URLs. Source SHA-256 and dimensions are checked; rerun generation when originals change. Review desktop/mobile crops, logo transparency and gallery previews. Homepage preloads only the first story with the corresponding media and srcset/sizes; other stories remain template-inert until selected. Re-measure Lighthouse under identical conditions. Actual derivative sizes and LCP are not yet measured.

## MP7.13.5.7 — Static compression and CDN cache boundary

WhiteNoise retains manifest hashing and legacy original filenames; Brotli is an explicit dependency. Debug unversioned TTL defaults to zero; production defaults to 300 seconds (override 0–3600). The dynamic cache boundary runs after WhiteNoise and emits Cloudflare-CDN-Cache-Control: no-store; account responses and session-cookie HTML receive private/no-store browser headers. No gallery media Worker changes. See [static delivery runbook](mp713-static-delivery.md) for edge configuration, rollout, rollback and verification. Tests are authored but deferred until final QA; no live CDN or Nginx change is implied.

## MP7.13.5.8 — Animation and main-thread work

The homepage hero stays user-controlled with its original 420 ms transform/opacity reveal, releases the animation state when finished, and skips/clears it for reduced motion or hidden documents. The shared shell avoids redundant back-to-top DOM writes and reads the existing CSS glyph inventory once rather than resolving pseudo-element styles per known icon; unsupported/dynamic icons still use the original fallback. Intelligence comparison writes are frame-coalesced with final change flush, and layout/paint containment is limited to its already-clipped, aspect-ratio-defined preview. Re-selecting unchanged showcase, intelligence, workflow and marketplace states avoids DOM updates. Desktop login carousel autoplay is gated by viewport intersection, document visibility, hover, focus, breakpoint and motion preference; manual controls remain. No blanket content-visibility, persistent will-change, page-wide containment, timers on public marketing pages or new libraries. Existing responsive layouts and no-script fallbacks remain.

Deferred acceptance: run the full opt-in Chromium suite, including hero animation cleanup, dynamic icon fallback and login autoplay policy. Inspect login carousel on resize, focus/hover, background tabs and reduced-motion toggles. Confirm editing slider final value after rapid input, keyboard and pointer use. Capture comparable DevTools Performance traces (mobile throttling and desktop), Lighthouse TBT/LCP/CLS, main-thread scripting/style/layout/paint durations and interaction responsiveness. Do not claim measured performance improvements before collecting evidence.

## MP7.13.5.9 — Resource discovery and critical rendering path

Homepage hero CSS is discovered first within the page stylesheet block, and hero/pricing scripts precede the desktop demo loader. Six desktop-only section stylesheets are media-qualified at 768px; a mobile-only refinement sheet is qualified at 767px. Nonmatching CSS can still be downloaded by browsers but need not block first rendering. Shared hero, pricing, navigation, accessibility and mobile visibility rules remain synchronous to avoid unstyled content. Replace homepage's legacy home_responsive.css link with public_home_shell.css retaining its generic background, main overflow, container and reduced-motion rules; the old file remains in the repository. Four desktop demo scripts are requested only when the desktop breakpoint matches, with low fetch priority and independent async execution. They are loaded once per page, including after resize; server-rendered fallbacks remain if a module fails. Lazy homepage sample photos receive low fetch priority; initial hero preload and responsive source selection remain unchanged. No speculative route prefetch, third-party preconnect, global script deferral, or asset bundling step added.

Deferred acceptance: browser resource-request test at phone/desktop widths and both resize directions; confirm desktop modules never requested on initial mobile load, all desktop controls initialize after resize without duplicate requests, and pricing/hero controls work at both widths. Verify no-script/blocked-module fallbacks, visual parity, keyboard focus, responsive preload/currentSrc equality, no duplicate LCP transfer, no unexpected font requests, and absence of FOUC. Record cold/warm DevTools HAR and Lighthouse traces under equivalent mobile/desktop network conditions; compare render-blocking CSS, initial JS requests, bytes, LCP/TBT/CLS and request priorities. Media attributes are not proof of zero CSS downloads and all performance claims await measurement.

## MP7.13.5.10 — Performance observability and regression guardrails

See [performance diagnostics runbook](mp713-performance-diagnostics.md). Opt-in route-only server timing and structured log events, DEBUG-only local browser snapshots, explicit source budgets and an offline Lighthouse JSON regression checker are implemented. CI runs deterministic diagnostics/source-budget contracts. Existing query-budget and browser network contracts remain required. No RUM upload, third-party analytics, production dashboard, or automatic Lighthouse collection is enabled. Newly authored checks remain unexecuted pending final acceptance; collect comparable baseline/candidate reports and confirm provisional budgets before release.

## MP7.13.5.11.2A — Authenticated public navigation assets

The first candidate mobile audits exposed original profile photos requested while the navigation was closed, plus the full icon CSS/font on signed-in lean routes. The shared lean shell now uses its SVG mask subset for both authentication states; account, workspace and notification category glyphs are included. Unknown dynamic icons still restore the legacy stylesheet when necessary. The original profile photo and inline workspace logos are inert data attributes until their elements intersect the viewport after the menu is initialized. Fixed dimensions and the default avatar keep the slot stable; failed images and no-JS sessions retain the default avatar. Non-premium workspace markup and private workspace icon dependencies remain unchanged. Notification and workspace styles/scripts, badge counts, authorized links and CSRF-protected actions remain available. No new thumbnail service, upload modification, cache policy or backend query change; visible desktop avatars still use the original image at low priority. The observed mobile transfer reduction is not yet measured. Acceptance: signed-in and signed-out mobile/desktop request captures, account/notification/workspace interactions, no full icon request for known glyphs, no original photo/logo request while hidden, original on visibility, and fallback behavior. Added targeted Django and opt-in Chromium contracts; execution deferred to correction validation.

## MP7.13.5.11.2B — Authenticated response latency

For read-only homepage/products/pricing requests only, coalesce three reverse one-to-one profile reads, unread notification count and pending invitation existence into one user-scoped SQL statement. Reuse relation caches on the already session-authenticated user and the request-local unread/invitation snapshot; keep active membership enumeration and endpoint permission checks intact. No cross-request cache, schema change, connection-setting change or pricing staleness. Optional default-connection query counts/timing and fixed phase breakdown added to the existing diagnostics. Targeted tests cover relative query reduction, notification freshness, scope and privacy. Run the targeted tests and compare like-for-like signed-in/signed-out timings before mobile acceptance. Query reduction and latency claims remain unverified by actual execution.

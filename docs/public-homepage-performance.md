# HP12 — public homepage performance

## Baseline (Git blob sizes; uncompressed source bytes, not measured network transfer)
- Initial mobile hero: 1,173,368 bytes.
- Client-discovery mobile hero: 1,656,234 bytes, already deferred until selected.
- Shared logo: 1,384,427 bytes.
- Legacy script chain: more than 500 KB, loaded on modern pages despite native interactions.
- HP11.1 already moved full sample-gallery photos and scripts off homepage.

## Implemented
- Only homepage, pricing, and public gallery demos opt into the lean asset shell; other routes preserve the existing plugin chain.
- Remove legacy scripts, duplicate pricing JSON, unnecessary homepage overrides and mobile rail script. Keep shared main.css and imports for visual stability.
- Keep notification drawer and workspace switcher assets for authenticated visitors. No public pricing query on demo routes.
- No blocking preloader or decorative pointer on modern pages. Native back-to-top supports reduced motion and focus.
- Gallery demo cover uses eager/high priority loading. Hero already uses a responsive picture and fetch priority, other stories remain inert until selected.

## Binary assets
Run python manage.py optimize_public_assets (dry run). Then run python manage.py optimize_public_assets --apply on a clean working tree. Review actual image quality at desktop/mobile, use Git diff to inspect changed assets, then commit the binary changes. No image changes are required for the code to work. The command only touches an explicit static marketing allowlist, retains aspect ratio, alpha and ICC profile where available, and accepts candidates only when at least 15% smaller. No user-uploaded images are processed.

## Release measurement
Run browser regression and collectstatic on the deployment build. Compare cold-cache mobile/desktop Lighthouse or DevTools measurements on the same device, network and server: LCP, CLS, TBT, transferred bytes and request count. Use field data for INP. Targets: LCP <= 2.5s, CLS <= 0.1, INP <= 200ms (75th percentile real visits). These are targets, not observed results. Retain main.css and vendor CSS imports until a measured coverage audit confirms safe removal; do not claim a Lighthouse score before running it.

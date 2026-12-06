# MP7.13.5.7 — Static delivery runbook

## Origin contract

Install requirements and build static assets in an isolated candidate release before switching traffic:

    python -m pip install -r requirements.txt
    python manage.py build_public_responsive_assets --apply
    python manage.py build_public_responsive_assets --check
    python manage.py collectstatic --noinput

WhiteNoise produces Gzip and Brotli sidecars where beneficial. Already compressed images/fonts need not have sidecars. Manifest URLs are immutable; plain URLs have a short TTL (production default 300 seconds, debug zero). Keep original filenames for legacy references. Never cache application HTML at the edge, even anonymous HTML, because sessions, CSRF and pricing may change. The origin sends Cloudflare-CDN-Cache-Control: no-store for dynamic responses and private/no-store browser headers for account routes and session-cookie HTML. This is defense in depth, not a substitute for the edge rule.

## Nginx — operator review; not applied

Inspect the active virtual host with nginx -T. If /static/ is already proxied to Gunicorn, preserve upstream cache headers and Accept-Encoding negotiation. If Nginx serves /static/ directly via alias/root, it bypasses WhiteNoise; after reviewing the existing upstream, route /static/ to the existing Django upstream instead, or separately implement and verify equivalent manifest-aware cache and sidecar negotiation. Do not copy an unknown socket or replace the whole virtual host. Do not add blanket expires or Cache-Control headers, force compression of already encoded bodies, strip Vary, or cache dynamic routes. Run nginx -t before reload. Preserve existing security, upload, timeout and media routing settings.

## Cloudflare — operator review; not applied

Use two mutually exclusive Cache Rules scoped to the public application hosts:

    (http.host in {"lumispixel.com" "www.lumispixel.com"} and starts_with(http.request.uri.path, "/static/") and http.request.method in {"GET" "HEAD"})

Set eligible for cache; Edge TTL respect origin Cache-Control (bypass if missing); Browser TTL respect existing headers. Keep the default query-string cache key. Do not override origin TTL or cache errors. Enable supported HTTPS compression and allow edge negotiation.

    (http.host in {"lumispixel.com" "www.lumispixel.com"} and not (starts_with(http.request.uri.path, "/static/") and http.request.method in {"GET" "HEAD"}))

Set bypass cache. Ensure no later overlapping rule, Page Rule, Worker or cache-everything setting overrides either rule. Do not apply these rules to media.lumispixel.com, media-dev.lumispixel.com, custom photographer domains, or signed gallery delivery Workers. Confirm origin cache control and path normalization are respected; probe encoded and noncanonical URLs in staging for cache deception. Export existing rules before changing them. If earlier rules cached dynamic content, remove those rules and purge affected URLs before accepting traffic.

## Release and rollback

Never collectstatic --clear against a live shared directory. Restart candidate Gunicorn workers after collecting because WhiteNoise indexes files on startup. Retain previous hashed assets and sidecars for overlapping releases and rollback, without overwriting candidate files or manifest. Do not purge immutable URLs for ordinary releases. Purge specific unversioned URLs if immediate refresh is necessary. Roll back app, manifest and static directory together; restore exported edge rules if needed. No database migrations.

## Deferred verification

Run python manage.py test config.test_static_deployment --verbosity 2 using the existing local test settings and synthetic data. On a production-like HTTPS candidate use the actual hashed asset URL from rendered HTML or the manifest. Check origin and edge separately for br, gzip and identity Accept-Encoding, correct decoded content and MIME, Vary at origin, immutable headers for hashed files and short max-age for unversioned files. Repeat successful GETs to observe edge HIT where applicable; HEAD alone is insufficient. Confirm missing assets do not return cacheable successful HTML, and dynamic HTML, account flows, signed URLs, session-bearing requests and private/API responses cannot be served from shared cache. Verify changing source content changes the hashed URL. Run full regression/browser and Lighthouse gates. Report actual transfer bytes only after measurement.

References: https://whitenoise.readthedocs.io/en/stable/django.html ; https://developers.cloudflare.com/cache/how-to/cache-rules/settings/ ; https://developers.cloudflare.com/cache/concepts/cache-control/

## Committed public CSS bundles (MP7.13.5.11.2D)

After changing any bundled source CSS, run `python scripts/build_public_css.py` and `python scripts/build_public_css.py --check`, then commit the generated static/css/*.bundle.css files alongside their source edits. Deployment continues to use ordinary collectstatic: generated files are committed and are fingerprinted/compressed by the existing WhiteNoise pipeline. Do not manually edit generated bundles. Do not combine legacy workspace styles into these bundles; keep the same-directory URL and ordered cascade contract. CI rejects stale bundles.

## Favicon and high-density mobile hero derivatives

The existing responsive asset build now generates PNG favicon candidates (32 and 180 pixels) and permits a native-width WebP candidate only for the four allowlisted mobile cinematic hero originals. Always rebuild and check the responsive manifest after pulling MP7.13.5.11.2E; collectstatic afterward. The template uses original fallbacks if a candidate is absent. Review generated sizes and visual quality before deployment; never remove original image files or apply this pipeline to user uploads.

MP7.13.5.11.3D expands the public responsive registry by 25 static homepage demonstration images and refines the candidate widths for six existing assets. Regenerate the manifest and derivatives with the same build/check sequence above before collectstatic; previous manifests are intentionally not considered current by --check. Keep all original images and prior hashed assets. The public template tag retains the original fallback if a variant is missing. Review actual candidates and DPR-dependent visual quality before deployment. No uploaded gallery photos are involved.

### MP7.13.5.11.4C/4D — Final critical-resource refinement

Anonymous homepage uses public_catalog_shell.bundle.css and anonymous pricing uses public_pricing.bundle.css; both are deterministic source bundles excluding product-only public_marketing_mobile.css, with pricing preserving route-before-shell ordering. Signed-in routes retain their original CSS order. Run python scripts/build_public_css.py --check. Heading font preloads are ordered first with high priority; all fonts and demand-loaded locale subsets are unchanged. The Get Started canyon preload is now viewport-independent and must match its eager high-priority image's responsive selection. Canyon widths add 744 and 840 and generated WebP quality is 74 (original unchanged). Run python manage.py build_public_responsive_assets --apply followed by --check before static collection and audits. Check actual image quality and selection across all public canyon uses; regenerate before deployment. No image quality or speed improvement claim without browser evidence.

## MP7.13.5.11.5B — Isolated production-style compression and static delivery validation

5A.2 returned 15 passing tests. The direct PostgreSQL comparison measured median app time home 176.13 -> 24.39 ms and pricing 163.61 -> 8.40 ms; persistent mode observed one connect across ten catalog requests versus ten in the close-each-request mode. The effective settings were subsequently identified as config.settings_test, which replaces the database with loopback PostgreSQL and inherits a potentially misleading DB_TRANSACTION_POOLING flag. The attempted pool experiment correctly refused mismatched safeguards. These results show local connection reuse benefits, not a comparison with a remote managed database or a production pool. Retain production connection defaults and defer Redis pricing caching, SQL restructuring and additional database experiments for this release until deployment evidence warrants them.

Use a separate development environment whose config.settings points at the intended development database (with the six billing migrations and launch plans present). Do not use a production database. Test settings intentionally use unversioned static storage and local test DB/cache; do not use them for candidate delivery. Run:

    python manage.py test apps.core.test_public_static_delivery config.test_static_deployment.StaticDeploymentTests.test_static_response_cache_and_compression_contract --settings=config.settings_test --verbosity 2
    python manage.py validate_public_static_delivery --settings=config.settings > static_delivery_profile.json

The new command requires config.settings and DEBUG=True at entry. It checks committed CSS and the responsive source/derivative manifest (if stale, run python manage.py build_public_responsive_assets --apply --settings=config.settings, then retry). It runs collectstatic in a new disposable temporary root with the production manifest backend, DEBUG=False, WhiteNoise auto-refresh and finders disabled, unversioned max-age 300 and retained original filenames. No live staticfiles directory, existing manifest, .env, deployment settings, source files or uploaded photos are modified. It uses the actual Django WSGI application with a synthetic loopback HTTPS request and closes each response, including streamed assets. These are production-style static overrides, not the complete deployed settings/environment. No server or browser required; the real anonymous document views read the configured development catalog.

Checks: every committed public CSS bundle and two shared JS scripts negotiate identity/Gzip/Brotli, decoded bytes equal the collected fingerprinted file, MIME, encoded Content-Length, Vary: Accept-Encoding, public immutable cache and at least one-year max-age. Verify three critical WOFF2 fonts and representative generated favicon/canyon images remain identity-encoded (already compressed). All registered generated responsive candidates must have collected manifest entries and files. Verify original core stylesheet remains negotiable with 300-second public max-age and no immutable directive. All four documents must be HTTP 200 HTML with expected hashed CSS URLs, dynamic edge no-store, and four launch plan markers on the two catalog routes. Get Started and a synthetic session-cookie Products response require private/no-store; this is a boundary check, not an authenticated session test. A deliberately missing static path must be HTTP 404 with dynamic edge no-store. Report actual local WSGI response-body bytes by encoding; no network header bytes. Calculate illustrative HTML gzip level 6 and Brotli quality 5 sizes offline from real identity documents, not wire measurements. No response HTML, cookies or credentials exported. Fixed metrics only. A successful report establishes candidate WhiteNoise behavior, not Nginx or Cloudflare behavior.

### Deployment validation (deferred to the consolidated release gate)

The repository has a Gunicorn configuration and separate media Workers but no active Nginx virtual host or exported Cloudflare public cache rules in this review. Preserve current routing and verify the real origin and edge separately on an approved candidate HTTPS host. If /static/ is directly served by Nginx, WhiteNoise is bypassed and its headers/sidecars must be implemented equivalently or requests passed to the existing upstream. Inspect actual nginx -T locally (do not share secrets), run nginx -t before a reviewed reload. Use the actual hashed CSS URL from the candidate HTML, GET with Accept-Encoding: identity, gzip and br; verify encoded response bytes and decoded equality, MIME, Vary, immutable, and repeat edge GET for HIT where eligible. Do not double-compress already encoded responses or media. Verify unversioned TTL and dynamic no-store/bypass with signed-out and synthetic signed-in sessions, and missing paths. Keep app/manifest/static assets in the same release and preserve previous hashed files.

For dynamic HTML compression, review the actual reverse proxy and CDN compression policy first; do not enable blanket dynamic response compression or shared caching. Account/session/CSRF-bearing responses can contain secrets and attacker-controlled input, creating compression side-channel risks (BREACH). Use a security-reviewed policy before compressing any dynamic HTML, and validate cache bypass separately from compression. Offline size estimates cannot justify disabling cache/security protections. Do not change Nginx, Cloudflare, middleware, compression or database production settings in this story. Repeat the performance audits against the production-equivalent candidate once actual origin and edge behavior are known. Local command and focused tests await execution; no actual wire compression, edge cache hit, performance improvement or release approval claimed.

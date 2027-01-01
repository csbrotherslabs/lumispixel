# Current engineering status and handover

## CW1.B–I • 2026-12-24

[Commerce implementation and acceptance](CW1_COMMERCE.md). Owner approved the seven discovery decisions. Focused isolated database and browser checks passed. Full project CI, visual comparison and owner walkthrough pending. Migration 0057 required. No merge or activation.

## CW1.A — Commerce discovery and proposed foundation · 2026-12-24

Base dev 44946dad7b5c0e3bca4d73a4391859e5938c471d (PR #1219). All batches on feature/commerce-workspace-catalog-pricing-and-presets. Planning only, awaiting owner decisions. No application changes, test execution, CI dispatch or activation.

### What to preserve

- Dashboard commerce_library is owner-only with financial visibility. Keep the commerce/library/ route as a compatibility entry. Replace its create-only forms with a dedicated Commerce destination using shared lp components and persisted data. Gallery access and financial scope remain separate checks. Never give gallery editors implicit access to studio costs.
- Galleries migration 0056 follows 0055_asset_scope. studio_catalog.py defines lists, prints, promotions and presets. gallery_commerce.py handles local g and shared s keys, draft/publication, pause, schedules, currency, row locks and updated_at checks. Preserve legacy null-plan behavior and scoped gallery order detail.
- print_photos.py rechecks client-ready photos. client_gallery_print_store enforces token access, print permission, enabled store, expiration and private no-store responses. Preserve ownership, deletion, retention, signed derivatives and client visibility checks. Never copy originals, URLs or consent into a preset.
- Billing services.has_entitlement resolves plan codes. Confirm code and plan mapping before enabling new capabilities. Keep client invoice ledger, dashboard payment actions, gallery orders and SaaS subscription billing separate. The reviewed print route renders a catalog. It does not establish a checkout or lab integration.

### Proposed contracts pending approval

1. Retain StudioPriceList and StudioStorePreset. Separate studio product identity from list membership. Add studio products and variants (including a default variant), evolve StudioPrint into the list offer linked to a variant, unique per list and variant. Keep legacy IDs and preset M2M. Use explicit product defaults per list and variant overrides. Require same studio, currency and active state across every relation. Archive instead of cascading removal. Keep StoreProduct and ProductVariant gallery-local.
2. Introduce additive nullable links, backfill one product and default variant per old print without name matching, reconcile IDs, currencies, prices, images and preset counts, then enforce constraints. Preserve dual readers and pause incompatible publications before rollback. Capture existing shared publications at verified current values before permitting edits. Flag unresolved rows for review. Never infer original historical prices or rewrite orders.
3. Current resolve reads live offered rows. Freeze reviewed public labels, variant attributes, amounts, currency, promotion terms and stable asset references in a versioned published_catalog payload. Keep source revisions and explicit overrides in draft_catalog. Avoid duplicate revision tables initially. Never expose costs. Normal edits require diff, explicit reapply and republish. Emergency withdrawal and access revocation take effect immediately. Order items retain unit and line amounts. Future checkout must independently snapshot currency, options, discounts and totals.
4. Recompute Decimal prices on server from cost C plus fixed amount, C × (1 + markup), or C / (1 − target margin). Round target prices upward to currency precision. Reject invalid rates, nonpositive sales, overflow, missing required costs and mixed currency. Preview bulk changes before atomic confirmation. Show gross profit and margin before fees, taxes and shipping. Keep USD/CAD/EUR/GBP and no FX.
5. One default preset per studio, never auto-publish. Pin selected offers, presentation, schedule rules, fulfillment preference and restrictions. Gallery Store previews differences, applies explicitly to draft, then selects eligible photos, narrows products, previews as client and checks readiness. Require a currently eligible photo for new personalized publications. Explain that all eligible includes later eligible uploads. Revalidate on every read. Presets cannot grant access or digital rights.
6. Enforce CSRF, scoped reads/writes, entitlements, server validation, atomic locks, revision conflicts, idempotent retries and redacted actor audit. Reject stale list/preset revisions on apply and publish. Paginate inventory and photo selection instead of serializing all offers and copies into the editor. Keep media private, sign on demand.

### Delivery and acceptance

- B shell, policies and compatibility routes. C products, variants, migration and legacy protection before editable prices. D price calculations and bulk preview. E preset lifecycle and defaults. F Store application, photo eligibility and readiness. G shared preview. H responsive, keyboard, query and performance checks. I acceptance and handover.
- Start with Catalog, Pricing and Store Presets. Add Overview only with useful persisted activity. Keep existing order and promotion access. Defer full order operations, discount engine, standalone settings, live digital delivery, lab fulfillment, checkout, payouts and tax automation.
- Confirm physical-first scope, price freeze and withdrawal policy, owner permissions, subscription mapping, photo scope and pricing rules. Recover approved sketch before visual signoff.
- Static source review only. Start regression with apps.galleries.test_gallery_commerce and apps.galleries.test_workspace_refresh. Verify migration plans, backfill and rollback on SQLite and PostgreSQL, concurrent writes on PostgreSQL, tenant/role boundaries, pricing, stale/repeated apply, historical orders, governance, signed media and client filtering. Require desktop/mobile sketch comparison, accessibility, performance, owner walkthrough and final required CI. No merge or production activation without separate approval.

Last verified: 2026-12-20. Rolling snapshot; verify live refs and PRs before work.

## UI1.K follow-up · Photographer credit template compatibility

Reproduced the line 6 gallery_portrait TemplateSyntaxError with a stale gallery_qr library. scripts/start_dev.py runs Django with --noreload. The attribution now uses only built-in Django template syntax and reads an optional PhotographerProfile.gallery_portrait_url property. The publication eligibility and matching-photo checks remain in effect. With older Python code the credit renders initials. Restart the development stack after pulling Python changes. No schema change.

Passed isolated Django 5.2 template compilation without custom tags, four credit tests with a fixture publication registry, glass controls rendering, Python compilation, and 384 Chromium layout cases. Full application CI and local Windows confirmation pending.

## UI1.L · Gallery information controls

The shared glass_controls.html SVG view boxes scale the move dots and collapse/expand strokes to 6/7 of their previous size. Button dimensions and behavior are unchanged. Local Chromium verified icon scale and 44px targets across 54 expanded and collapsed layouts, plus touch, drag and position restoration. Verify the latest PR gates before merging.

## UI1.K · Gallery photographer attribution

The shared photographer_credit.html component renders a two-line credit and a published portrait or initials. Only an eligible account with a matching published portrait can supply an image. Reuse the gallery website destination when present. Sample designs show unlinked example branding. Cinematic keeps its stage chapter strip and places the new credit after the browser grid. The fixed search control is unchanged.

Local isolated checks included 384 Chromium combinations of widths, names and view contexts, 15 simulated search cases, 20 share/QR permission contexts, three credit render tests and the gallery controls test. The local publication fixture used the account predicate with a sample theme registry. Full integration and physical mobile testing remain outside these checks. Review current PR gates before merging.

## UI1.J · Consistent dashboard and library navigation

View all galleries and Back to dashboard share client-gallery-nav-link in client_dashboard.css. Keep the gallery grid and back arrow icons and their existing destinations. Verified the normal, hover and keyboard focus styles at twelve widths from 280 to 1440px in isolated Chromium. Both controls measured 36px tall. Checked 28 gallery layouts and action destinations. Verify current PR checks before merging.

## UI1.I · Dashboard gallery credit alignment and actions

Removed the horizontal inset from the photographer credit. Both dashboard actions now have a 40px visible minimum with an extended pointer target of at least 44px. The 14px gap above the actions, carousel spacing, cover dimensions and separate gallery library styling are unchanged.

Isolated Chromium checks covered alignment, hit testing and dimensions in 28 layouts at 14 widths (280–1440px), 66 photographer credit cases, action destinations, keyboard menus, carousel snapping and cover fit. Check the latest PR head before merging.

## UI1.H · Dashboard welcome panel and photographer credit

At the existing mobile breakpoint (up to 800px), the client name is 16px semibold, activity counts are 15px semibold and labels are 12px regular. Dashboard photographer credits have a transparent background at all widths. UI1.G spacing and cover sizes remain intact.

Isolated Django and Chromium checks covered 15 welcome panel widths, 28 comparisons against 24063688, 77 card layouts, 66 credit checks, action links, carousel snapping, cover fit and keyboard menus. Check PR #1231 on the new head before merging.

## UI1.G · Client dashboard gallery cards

Baseline a2753754. The phone carousel gains about 4.5% width per card with a 10px gap. Cover height increases by about 9% including the width change. Dashboard actions retain 44px minimum height and 14px separation from the metadata. The dashboard uses a blue-gray credit row and smaller View all galleries text. The gallery library and access logic are unchanged.

Isolated Chromium checks passed for 28 before/after layouts at 14 widths (280–1440px), carousel snapping and cover fit, keyboard menus, 77 card layouts, 66 credit checks and action destinations. Prior consolidated CI applies to the baseline only. Check PR #1231 on the new head before merging.

## UI1 · Consolidated acceptance (PR #1231)

The 17 isolated local check groups passed on ce698b69, including 77 card layouts, 66 credit checks, 20 sharing and QR contexts, 15 semantic search cases and ten footer widths. The floating button matched its baseline at four widths. These checks use synthetic fixtures and Chromium.

Initial semantic CI exposed two obsolete expectations. Check both edges of the expanded form against the dock and verify the floating toggle returns on dismissal. Clearing a pending request must abort it, reject stale results and disable empty submission until a valid query is entered. All seven client search browser cases passed in isolation after the test update. Application code is unchanged. Verify the latest PR checks before sign-off. No merge or deployment approved.

## UI1.F · Client dashboard footer

Dashboard-only styles in client_home.css refine typography, rules and icons. The shared client footer markup, desktop structure and accordion behavior remain intact. Keep the dashboard stylesheet version in sync when updating it.

Isolated Chromium checks with the Django footer and local URL fixtures passed at ten widths from 280 to 1920 px. Verified computed sizes, 44 px minimum control heights, keyboard and pointer operation, no horizontal overflow and stable desktop section placement. The social links wrap at 280 px. Physical devices and consolidated CI remain unverified.

## UI1.D.1 · Expanded semantic search

The shared gallery search field uses an inset submit arrow, a single clear control and a busy indicator. The floating sparkle remains unchanged. A 200 ms delay lets a direct click land before mouse hover opens an empty field. Reopen a retained query explicitly to prevent accidental resubmission.

Isolated Chromium checks with simulated search responses passed for public, invited and photographer preview galleries across five layout cases. Collapsed button screenshots matched the baseline at 320, 390, 768 and 1440 px. Checked busy states, dismissal, viewport changes, cancellation and stale responses. Physical devices and live AI remain outside these checks. Discretionary CI deferred until consolidated acceptance.

## UI1.E · Dashboard photographer credit

Keep the dashboard card credit on one line. Truncate only the name at the available width, retaining the full text, title and external link arrow. The library layout is unchanged. Isolated Chromium checks passed for 66 linked and unlinked credit cases and 77 card action layouts across 11 widths from 280 to 1440px.

## UI1.E · Client gallery card actions

Keep the dashboard and library action links on a single grid row with a 44px minimum height. Reserve more width for Ownership & access on narrow cards and omit its decorative icon at 245px of card body width or less. Both labels can wrap within their own columns. The original URLs and tab behavior are unchanged.

Isolated Chromium checks passed for 77 rendered cards in single, carousel and library layouts at 11 widths from 280 to 1440px. Checked horizontal alignment, equal heights, gaps, overflow and link attributes. Verified same-tab ownership and separate-tab gallery navigation against fixture destinations at 320px. Consolidated acceptance and live review pending.

## UI1.C and UI1.D · Mobile semantic search

The shared search panel reserves space for pinned gallery controls and the visual viewport, updates on scroll and resize, and resets scrolling when a new query starts. A text field with searchbox semantics and search keyboard hints keeps one application clear button. Results dismissal remains separate. Existing request, preview and watermark paths remain in place.

Isolated Django/Chromium fixtures with simulated search responses covered five gallery layouts and public, invitation and preview modes. Checked 320, 390, 430, 768, 844 landscape and 1440px widths, toolbar expansion, scroll, photo preview, watermark elements and dismissal. Simulated visual viewport changes, abort and stale response checks passed. The new browser regression ran with an isolated display fixture. Physical mobile browser, live AI backend and full application CI validation remain pending.

## UI1.B · Gallery title sizing

Expanded titles use 26–32px on desktop and 20–22px on mobile. Collapsed titles use 14px and 13px respectively. Removed the compact cover override that also affected folded titles. Chromium fixtures passed 112 size and containment checks across 14 variants at 320, 390, 768 and 1440px plus six long-title dialog checks.

## UI1.B · Gallery access template fix

The initial isolated harness explicitly registered gallery_layout and missed a template discovery failure. Load gallery_layout_key from the existing gallery_qr library instead. The key format is unchanged. Added a Django render regression using normal app discovery. Verified the controls, 14 gallery and preview fixture renders, and PNG generation without manual library registration. Restart the development process after pulling the Python changes.

## UI1.B · Movable gallery information

2026-12-31 · Standard, Story, Masonry, Cinematic and fallback delivery share glass controls with live photographer previews. The four sample designs use the same controls with their original sample content. The panel opens expanded on first visit. Drag the grip, tap to cycle corners, use arrow keys (Shift for larger steps), or press Home to reset the position. Collapse and expand with the minus and plus buttons. Browser-local coordinates are fractions of available space, scoped by an opaque gallery key and preview mode. No configuration writes. Storage is optional.

Local verification used isolated Django hero templates, sample pages and Chromium. All 14 variants passed at 320, 375, 390, 430, 768, 1024 and 1440px. Checked 20 sharing/QR render contexts, touch emulation, pointer and keyboard movement, reload, orientation, denied storage, long text and invalid preferences. The new SharingInterfaceTests.test_movable_glass_panel ran with an isolated display fixture. JavaScript syntax and Python compilation passed. Full Django integration, physical device review and consolidated CI remain pending.

## UI1.A · Client dashboard phone navbar

2026-12-31 · At 700px and below the fixed dashboard header uses a 60px height, left-aligned branding and a 44px minimum menu target. Keep 16px above the welcome card. Chromium template fixture verified initial and sticky layouts at 320, 360, 390, 430 and 700px and unchanged header measurements at 768 and 1440px. Full application acceptance deferred.

## UI1.A · Mobile header alignment

2026-12-31 · Aligned the signed-in drawer wordmark and 44px rounded close button with the account card. Retained the existing close handler and keyboard focus target. Five isolated Django tests and Chromium fixture checks at 320, 375, 390, 430 and 768px passed, including both switcher states, alignment and close activation. Application acceptance and consolidated CI pending.

## UI1.A · Mobile identity correction

2026-12-31 · Use User.full_name in the signed-in drawer, falling back to My Account when blank. The previous get_full_name lookup was missing and exposed the login email. Limit this drawer's wordmark to 144px with its natural proportions. Five isolated Django tests passed using the actual unsaved User model and fixture notification and URL handling. Chromium fixture checks passed for five states at five widths. Explore unchanged. Live acceptance pending.

## UI1.A · Mobile account drawer

2026-12-31 · feature/ui1-mobile-gallery-refinements. The signed-in mobile drawer uses one charcoal account panel, full name, a single notification count and a native inline workspace disclosure. Render only authorized alternatives when a workspace is active. Keep inactive destinations selectable, preserve new-tab links and CSRF-protected POST forms, and omit the disclosure for a sole active workspace. Explore, guest markup and desktop switcher behavior are unchanged.

Four isolated Django template tests passed with fixture URLs and unread counts. Chromium fixture checks covered 320, 375, 390, 430 and 768px, including keyboard navigation, long labels, single and absent workspaces, guest state and overflow. Full application integration, device review and consolidated CI remain pending. No merge or deployment.

## SS1.F.7 · Edit Gallery and Client Access review

The two settings pages now confirm discarding changes and following ordinary same-tab links while dirty. Keep editing and Escape preserve input. Refresh, closing and browser history rely on browser-native beforeunload where supported. No draft or password is persisted in browser storage. Edit Gallery uses mobile section links and scales its cover framing to the viewport, preset, fit, zoom and position. See [device retest](SS1-B-release.md). Hosted checks and merge remain deferred.

## SS1.F.1–F.6 · Gallery modernization and smart social sharing

2026-12-30 · feature/ss1-b-gallery-photo-sharing. Stabilized distinct navigation, hero share and QR controls, compact desktop covers, long mobile credits and empty galleries. Updated regression coverage for delivery, gallery management, permissions, ownership and sharing. See [local checks and rollback](SS1-B-release.md). Physical-device handoff, final acceptance, hosted CI and merge remain pending. Prior SS1 authorizations below apply to earlier work only.

## SS1.K.1 · Pre-merge qualification

The owner reported 148 SS1 checks and 22 existing gallery integration tests passing on the SS1 checkout. CI is authorized for the SS1 pull request against dev only. Verify the PostgreSQL suite, system checks, migration drift, browser regressions and all other applicable gates on the latest candidate. The local counts do not establish CI success. Merge, rollout and feature activation require separate approval. See [release checks and rollback](SS1-K-release.md).

PR #1223 initial CI identified an invalid JPEG in the customer download fixture and legacy QR, permission and title assumptions in tiled watermark tests. Exercise a decoded JPEG, actual radio controls and QR expansion, and both public and restricted tab titles. Application permission checks remain unchanged.

The full SQLite and PostgreSQL runs exposed more legacy fixture assumptions. Use valid JPEGs for private previews and downloads, grant download access explicitly for the paging test, and model the keyword-only watermark argument in both ZIP race tests. Missing static artwork must never expose an original cover. The delivery journey now checks the saved viewing policy after choosing private access and asserts there is no redundant view toggle. The original removal layout test passed on rerun and remains unchanged. Final CI is pending.

## SS1.K · Final integration and release readiness

[Release checks and rollback](SS1-K-release.md). Two isolated runs passed 148 checks each. The final run used the SS1 migrations on disposable PostgreSQL. Substituted project dependencies limit this evidence. The Android WhatsApp self-chat confirmed the single card and clickable caption on the restricted gateway. Messenger rich previews remain unresolved. Verify the full project, worker and storage integration and obtain CI authorization before release. No runtime changes, rollout, Commerce edits or CI activation in this batch.

## SS1.J.3.3 · Unified card and gallery link

Share card requests one JPEG with the public gallery URL as the only text. No separate URL field, description or device fragment is sent. The image footer reads LUMISPIXEL. Individual photo exports stay file-only and Link retains URL-only sharing. The receiving app controls caption retention and clickability. If omitted, use Copy link. Unsupported combinations and rejected shares allow an explicit image-only attempt with fresh authorization. Cancellation never starts a retry.

Repeat the controlled SS1.J.3.2 session with the updated gateway process. In a private WhatsApp self-chat verify one image and one tappable caption leading to the restricted gallery page. Record device and OS, caption retention, fallback and cancellation. Browser mocks establish the requested payload only. See SS1.K for the subsequent Android WhatsApp evidence.

## SS1.J.3.2 · Controlled card export and device acceptance

Only the separate operator command enables the temporary test. The SS1 SITE workspace stays on 8792 with preview exports disabled. Stop any previous listener on 8791. In SS1 SITE run `python -m apps.social_previews.ss1_prepare --prepare 510865ac-31ef-4bde-a649-d349dad3bbcd` and confirm SS1 Sunset Test. Use the returned cover UUID, not an earlier version. For desktop run `python -m apps.social_previews.ss1_device --cover COVER_UUID` and open its private local URL. Stop with Ctrl+C.

For phone testing start `cloudflared tunnel --url http://127.0.0.1:8791` in a second terminal. In SS1 SITE run `python -m apps.social_previews.ss1_device --cover COVER_UUID --origin https://NAME.trycloudflare.com` with the current exact HTTPS origin. Scan the temporary local QR privately. The fragment is removed on load. Rescan after reload. Never share the QR, private URL or request headers. The public test gallery and pinned JPEG are accessible through the tunnel during the 15-minute window. The extra device page serves a shell and a key-gated GET for the approved derivative only. No workspace, original files, photo exports or arbitrary static paths are mounted. The whole test gateway stops serving after 15 minutes. Stop both processes once done.

Record browser, device, downloaded Square and Story dimensions, saved watermark visibility, native sheet or fallback, cancellation, received image and separate short link. Only send to your own test conversation. Check root, admin, workspace, health and unapproved gallery routes still return 404 externally. The short link opens the limited test landing page. Device and B2 acceptance remain pending until observed. No release or CI activation.

## SS1.J.3.1 · Sharing dialog visual refinement

The Sunset Test desktop recording showed the tabs shifting between panels, no visible gallery address in Link, and an indistinct gallery action in Photo. Anchor the navigation, show the saved URL, and provide an explicit Open gallery action. A loopback example uses the LumisPixel wordmark in the artwork footer without replacing the actual link. Only exportable cards show sending instructions. No activation or permission changes.

Check Link → Photo → Social card in the studio, then switch designs, enlarge Story and return with Escape. SS1 SITE remains example-only. Actual device sharing and the refreshed full workspace still require visual acceptance.

## SS1.J.3 · Premium social sharing cards

Client Access → Sharing & QR code → Share opens Link, Social card and Photo. Editorial is the default card, alongside Classic and Cinema. Square (1080 × 1080) and Story (1080 × 1920) keep the whole 1200 × 630 approved rendition, including saved social protection. Browser fonts and JPEG encoding can vary. A card is a flattened image. Copy the short link separately. Native file sharing is capability dependent and Download JPG remains available when authorized. Photo leads to the existing gallery viewer and its independent file permissions and quota flow.

The authenticated, studio-scoped GET checks editing rights, public eligibility, current cover revision, title visibility and saved branding. It rechecks after reading the approved JPEG and the browser requests a version check before delivery. No originals, extra storage writes, new public routes, feature activation or schema changes. Already delivered files cannot be recalled. Unsaved settings block card preparation. SS1 SITE has previews disabled and shows only an editor example without export. Leave flags unchanged. On an enabled test installation, check the generated JPG and native share sheet, title hiding, revoked access, and fallback download. Real-device and storage integration acceptance remain outstanding.

## SS1.J.2.1 · Live social watermark editor

The Client Access editor requests private, non-cacheable layers once on first use. The scoped workspace GET checks studio ownership, editing access and saved public cover eligibility. It returns the existing workspace preview URL and transparent artwork. A separate 1200 × 630 canvas draws the draft from that clean derivative, never over the generated social JPEG. The slider, position, scale, density, discard and expanded dialog run locally. The normal save and regeneration path remains authoritative. Browser resampling, source resolution and final JPEG encoding may differ.

Verify with SS1 Sunset Test on port 8792. Open Social watermark, adjust placement and opacity, check repeated and inherited modes, enlarge and close with Escape, then discard. Confirm the shared JPEG stays unchanged until a save and regeneration. Test phone scrolling with the studio header and save bar present. No migration, CI, deployment or Commerce change.

## SS1.J.2.2 · Export fixture billing prerequisite

The export fixture creates the free plan if absent before constructing a photographer profile. Transaction-test flushes can remove the migration seed. This keeps the real subscription signal and quota race intact without editing existing plans or touching runtime billing. Verified the missing-plan failure in an isolated PostgreSQL harness with the repository billing models, services and provisioning signal, then passed all 20 export tests starting with an empty catalog.

## SS1.J.2.1 · Export test isolation

SS1 SITE deliberately sets SOCIAL_PHOTO_EXPORTS_ENABLED=False. The enabled-route and quota concurrency tests now explicitly activate the feature with class-scoped Django test overrides. The disabled-route test retains its method-scoped False override and checks both endpoints. No changes to runtime configuration, permissions, export guards or migrations. Rerun the six SS1.J.2 test modules in the original session. Capture full error tracebacks if any remain.

## SS1.J.2 · Social watermark customization

Base 74f38c62d. Apply social_previews 0003 before using the updated app or workers. Existing preferences inherit gallery protection. No existing gallery is rewritten. Client Access → Sharing & QR code → Social watermark offers inherited, none, single studio text, profile logo and repeated text styles. Placement and size apply to single marks. Repeated text uses gallery density and custom size. Opacity spans 25–100%. The placement sample is illustrative. No separate logo upload or arbitrary URL is accepted. An unavailable logo uses studio text.

Preview only requires a visible cover mark. All images always uses the existing enforced gallery watermark. Explicit social branding applies to both social covers and individual share exports. Ordinary downloads are unchanged. The mark enters the live revision and the export recheck before quota consumption. In SS1 SITE rerun --prepare for the approved fixture after changing a mark. Inspect the new version. Previous social network caches and downloaded copies are outside the application. Validate real studio storage and device output before release. No deployment or Commerce branch operation.

## SS1.J.1.1 · Malformed gallery aliases

Invalid single-segment codes, including padded Base64, reach the strict decoder and return an uncached plain-text 404 before gallery authorization or template rendering. The workspace's shared 404 context previously queried pricing data. Keep ShortGalleryURLTests database-free. Valid links still delegate to the stable gallery access handler. Rerun the full project regression suite after pulling this fix.

## SS1.J.1 · Branded short gallery URLs

Base 61e2904b3. Use /g/<22-character-code> for workspace and client gallery sharing, native handoff and generated QR codes. The alias resolves the public UUID through the existing stable access handler without a redirect service, database migration or extra lookup. The configured public origin supplies the brand. Existing URLs, canonical metadata, invitation flows and individual photo deep links remain separate. Only the selected gallery alias is accepted on the restricted gateway. See SS1-I-acceptance.md for validation. Full project, physical QR scans and external short-link testing remain pending. CI frozen, Commerce independent.

## SS1.I.3.7 · Preview preparation validation order

Run development source and write-storage validation before configuring the restricted runtime. The previous second source check incorrectly rejected the runtime's required DEBUG=False. Both preparation modes retain their storage gates and run with debug and photo exports disabled. Retry --prepare in the existing SS1 SITE shell. No environment edits or permissions changes required. Live development B2 verification is pending.

## SS1.I.3.6 · Gallery permission initialization and consistency

Workspace creation and both duplicate actions initialize permissions in their existing transactions. Fresh policies disable sharing and downloads. The settings duplicate receives its own public UUID. Creating a policy through the existing print permission action uses the same conservative defaults without modifying other fields on update.

No bulk backfill or writes on read. Galleries without a policy show proposed settings and an explicit save button for editors. First save uses the existing scoped, revision-checked, audited Client Access transaction. Only explicit sharing choices can activate previews. Existing policies, including view restrictions, remain in place. No migration, CI dispatch, deployment or Commerce branch operation.

Full-project acceptance should exercise new gallery creation, both duplicate flows and a legacy first save. SS1 Sunset Test already has saved permissions and was listed as cover-ready before this change. Actual B2 generation and real-device acceptance remain pending.

## SS1.I.3.5.1 · Client Access alignment correction

Reproduced the nested two-column permission layout at 1442px and 1519px with the workspace wrapper present. Each permission group now places one action on each row. Desktop link previews preserve the social aspect ratio at a maximum width of 520px. The browser fixture includes the workspace selector and checks row positions, heading alignment and cover proportions. No backend changes.

## SS1.I.3.5 · Client Access layout standardization

Base 0d9fd4ebf. The permissions, protection and sharing panels share equal columns and stack at 820px of available form width. The QR button stays 72px with a large source and opens the existing dialog. Narrow screens use a horizontal link preview and stacked watermark controls. No backend, permission, export or URL changes.

107 checks passed in the isolated PostgreSQL harness with substitute domain models, including Chromium geometry checks at 320, 390, 768, 850 and 1440px. Full workspace review with real assets and real-device acceptance remain open. CI frozen and Commerce independent.

## SS1.I.3.4 · Client permissions and sharing

Base c4d7d02d1. Client actions are grouped under Downloads and Client feedback. The Access form and defaults leave stored view_gallery restrictions intact, including when a legacy client submits that field. Sharing & QR code keeps one revision-checked save, a QR dialog with PNG, SVG and print actions, and a responsive preview with a branded fallback. Studio examples use the scoped thumbnail route in the local SS1 fixture. They do not certify a public preview. Public delivery and export policies are unchanged.

Validate in the full project with the SS1 settings browser and social preview suites. Confirm the real gallery QR, cover and sharing targets on devices before acceptance. CI frozen. No deployment or Commerce changes.

## SS1 · Inline sharing preferences in Client Access

Base d6761f770. Gallery and photo switches plus live preview now sit inside Sharing & QR code beside the existing link and QR actions. The old GET redirects to #client-share. Client Access owns one share_gallery switch and one Save changes / Discard bar. Access policy, visibility, preferences and audit are updated in one transaction. Revision conflicts reject stale submissions. Existing sharing-only POSTs remain compatible.

Isolated PostgreSQL harness with substitute domain models passed 104 checks including 11 Chromium interface checks. Tested rollback, stale settings, form payload, responsive layout and discard. Full photographer workspace verification remains pending. No migration, CI dispatch, tunnel or Commerce change.

## SS1.I.3.3 · Local media Worker delivery

The reported SS1 SITE process uses http://127.0.0.1:8787 with no listener. Restore the repository's local Worker origin for signed development card variants. Uploaded covers can be downscaled directly from private upload storage in the scoped workspace. Keep the public gateway separate. The earlier production-labelled bucket diagnosis missed the documented shared bucket with separate private/dev/ and private/prod/ prefixes. Use only the read-only development Worker key. See [Worker setup](../../cloudflare/media-worker/README.md). No CI dispatch, deployment or Commerce edits.

## SS1.I.3.2 · Restore workspace cards during site-media testing

The SS1 site session disabled gallery B2 and directed existing workspace thumbnails to absent local files. The scoped card endpoint now redirects existing cards to the signed development media variant. For SS1 Sunset Test only, an explicit cover is downscaled to a private WebP on demand because staging has no derivative worker. No change to public gateway routes, gallery credentials or Commerce. Restart the 8792 server in the site session after pulling. Isolated PostgreSQL harness passed 58 focused cases. Real development delivery and the user workspace still need visual confirmation.

## SS1.I.3.1 · Development site-media preview

Base cac5a3af6. The prior session attempted to assign the existing development site bucket as gallery storage. Django refused startup. Use [the site session](SS1-I3-preview.md) for the approved public test rendition. No gallery B2 credentials, production fallback or global storage policy change. The standalone tools limit this mode to SS1 Sunset Test with an uploaded cover and a separate preview namespace. Treat the site JPEG as public. No live upload, tunnel, deployment, CI dispatch or Commerce changes.

Isolated PostgreSQL harness passed 94 checks including 54 focused cases. Site storage was simulated. Windows CMD and actual development B2 object permissions remain pending.

## SS1.I.3 · Development gallery selection and preview preparation · 2026-12-28

SS1.I.2 reported 45 tests passing but startup was blocked by a production-labelled B2 gallery bucket. Base 94294e50f. The operator confirmed a separate development gallery bucket exists. [Windows session and fixture guide](SS1-I3-preview.md).

- Added safe profile diagnostics, ephemeral development bucket overrides and a separate synchronous preparation CLI. No production fallback, gallery permission changes, remote CI, Commerce edits, migration or deployment. Keep the original gateway locked outside the approved session.
- Isolated PostgreSQL harness with substitute domain models and test storage passed 91 checks including 10 Chromium interface cases. The focused suite has 51 tests. Windows child shell, real development pool and private B2 readback require operator verification. No existing gallery selected or made public. Cloudflare remains closed.

## SS1.I.2 · Restricted development preview gateway · 2026-12-28

Owner reported SS1.I 133 + 10 + 8 passes at c00fe95eb. The existing pool and both B2 backends are development resources. Zero public galleries were reported. [Windows launch and rollback](SS1-I2-gateway.md).

- Added an opt-in standalone Waitress gateway with transaction-local PostgreSQL read-only enforcement and no regular application routing. Locked by default. A later selection pins both gallery and cover UUIDs. No configuration changes to the running dev site, no migration, no remote CI dispatch or Commerce edits.
- Isolated PostgreSQL harness with substitute domain models passed 85 checks including 10 Chromium interface cases, the concurrent quota race, attempted-write rejection and selected-cover revocation. Waitress 3.0.2 loopback smoke passed. Real hosted pool, B2, tunnel and devices remain unverified. No live galleries were selected or modified.

## SS1.I · Cross-platform acceptance in progress · 2026-12-28

Owner confirmed 131 + 10 + 8 SS1.H tests passing. Base c1020baca0cb on feature/ss1-smart-social-sharing. CI frozen. No Commerce edits, deployment, migration, flag change or external sharing.

- [Device run and evidence matrix](SS1-I-acceptance.md) covers six destinations. Added a read-only public origin preflight with fixture tests using rendered metadata and JPEG delivery. Chromium checks the exact gallery and file payload across four designs at two widths.
- Isolated harness passed 67 Django checks, 10 browser checks and 8 simulated device-controller cases. Row-lock test skipped locally on SQLite. Repeat SS1.H commands, now expecting 133 + 10 + 8 on PostgreSQL.
- Pending an approved reachable SS1 gallery and recipient-side evidence. No real app or public origin is marked passed.

## SS1.H · Automated sharing, privacy and performance qualification · 2026-12-28

Owner confirmed SS1.G passing with 120 regression tests shown. Base cd5094f69cf3 on feature/ss1-smart-social-sharing. SS1.H covers the automated portion of the combined H–I plan. No migrations, CI dispatch, deployment or Commerce changes.

- Added checks for private/password gate HTML, unrelated studios and foreign photos, disabled invitations, expired credentials, in-flight preference and cover revocation, mismatched rendition IDs, GPS-bearing inputs, rollback, metadata query counts and a two-session last-slot race. The race requires row locking and must pass on PostgreSQL. A skip does not qualify it.
- To pause new file exports, set SOCIAL_PHOTO_EXPORTS_ENABLED=False and restart web processes. Default True preserves SS1.E behavior. Both file routes return uncached 404 and fresh viewers omit file preparation. Ordinary downloads and permitted links stay independent. To pause cover delivery and generation, set SOCIAL_PREVIEWS_ENABLED=False and restart web, worker and scheduler processes. This keeps the existing metadata privacy rules and does not recall files or third-party caches. Restore prior values after validation.
- Isolated SQLite harness using substitute domain models and selected view functions passed 65 Django cases and 10 Chromium interface cases. One row-lock case skipped. Eight separate simulated device-controller checks passed. Warm metadata partial, 100 local samples per mode with a joined gallery and uploaded cover, median / p95 in ms: disabled 0.074 / 0.141, ready 1.171 / 3.099. Zero reads for protected or disabled cards. Ready uploaded cover uses two SELECTs plus savepoint management inside TestCase. Selected-photo covers require an additional lookup. These timings exclude full-page and network costs.
- Repeat SS1.G commands on the complete test project. Require 131 regression cases including the PostgreSQL race, 10 browser cases and 8 controller cases. SS1.I still needs approved public test media, real WhatsApp, Facebook, Messenger, Instagram DM, LinkedIn and iMessage evidence, platform versions, cache behavior and screenshots. No external shares authorized or attempted.

## SS1.G · Photographer sharing preferences · 2026-12-28

Owner reported 112 + 7 + 8 SS1.F passes. Base d3d277dd7043 on feature/ss1-smart-social-sharing. No Commerce, CI, rollout or merge changes.

- Client Access → Sharing settings opens a two-column form or a preview-first mobile layout. Scoped gallery updates lock the gallery and policies, detect stale revisions, and record changes atomically. Gallery links use the existing permission. The viewer's Copy photo link follows gallery links. File sharing independently requires the new permission plus SS1.E authorization. Watermarks, quotas and ordinary downloads retain existing rules.
- Apply social_previews migration 0002 before serving the updated code. Existing galleries retain previous behavior without a backfill. Title and cover opt-outs apply independently to metadata. Hidden covers fail live checks even for earlier URLs. External caches can retain old cards. The studio example may use the studio cover until a current rendition exists. Public cover generation still depends on SOCIAL_PREVIEWS_ENABLED.
- Isolated SQLite harness with substitute domain models passed 55 Django tests, 10 Chromium template checks and 8 device-controller checks. Full workspace shell, PostgreSQL concurrency, real phones and external previews remain pending. Repeat the SS1.F commands below with apps.social_previews.ss1_settings_browser added alongside apps.galleries.ss1_ui_browser.

## SS1.F · Desktop and mobile gallery sharing · 2026-12-28

Owner confirmed SS1.E 12 + 97 + 8 distinct passing tests and approved five mockup boards plus both refinements. Base 2bd121e02072, feature/ss1-smart-social-sharing. No migration, flag activation, merge, Commerce changes or CI dispatch.

- Replaced four separate dialog implementations with gallery_share.html, gallery_sharing.js and gallery_sharing.css. The shared gallery surface reads approved server metadata, prioritizes copying on desktop and the system share sheet on supported phones, and preserves QR download, existing access checks and invitation share tracking. Inherit the studio accent with contrast-aware text. Protected cards stay generic. A real cover still requires SS1.C active and current.
- photo_share.html uses the SS1.E controller in the shared viewer, including semantic results. A separate gesture prepares a quota-controlled file, then users can share or save without another debit. Hide allowance messaging for photographers and unlimited downloads. Preserve the prepared file when dismissing the panel and clear on photo change or viewer close. No substituted link on file sharing failure. Copy photo link is a distinct permission-controlled action.
- Photo links use the canonical gallery address with a numeric photo query, never the invitation or media URL. Resolve page after standard access checks, validate visibility and stable ordering, then open the requested photo. Album and favorites navigation clears the target. Removed or unauthorized targets fail closed.
- Local isolated harness passed 47 Django cases with substitute gallery models and 15 Chromium cases (7 interface, 8 device-controller). Actual templates, styles and scripts, placeholder media and simulated browser targets. Tested Standard, Story, Masonry and Cinematic desktop/mobile, fallback viewer, 320px, owner and unlimited cases, cancellation, manual clipboard fallback, keyboard dismissal and QR. Node syntax, compileall and pyflakes passed. Full project PostgreSQL, live B2 and external app acceptance remain pending.
- Run python manage.py test apps.galleries.test_ss1_links apps.galleries.test_ss1_exports apps.galleries.test_ss1_policy apps.social_previews.tests apps.galleries.tests --settings=config.settings_test --noinput, then python manage.py test apps.galleries.ss1_ui_browser --settings=config.settings_test --noinput and python -m unittest apps.galleries.ss1_share_browser. SS1.G owns the approved photographer settings. Third-party preview examples remain illustrative.

## SS1.E · Native individual photo export · 2026-12-28

Owner confirmed 24 + 73 SS1.D tests passed. Base e307de0ab147 on feature/ss1-smart-social-sharing. No migration, CI dispatch, merge, production or Commerce change.

- apps/galleries/photo_sharing.py exposes CSRF-protected owner and invitation POST routes. The client generates an X-Photo-Export UUID per explicit preparation. Render a bounded 2048px JPEG with stripped metadata and required watermarks. Reauthorize under the existing gallery quota lock before releasing bytes. Duplicate successful operations return 409 with no file. Charge the existing per-token download allowance once when issuing a copy. Owner activity stays separate. Sharing a gallery link and exporting a photo are independent. No delivery success is claimed. A dropped response or canceled share cannot undo issuance.
- Shared photo actions supply data-photo-export only for authorized downloads. The viewer emits lp:photo-selection and resets on navigation and close. static/js/client_photo_share.js accepts trusted clicks on data-photo-share-action values prepare, send, and save. Observe lp:photo-share-state (detail.phase and detail.message) and lp:downloads-remaining. No automatic file fetch, link substitution, clipboard action or forced save. Keep an already prepared copy for retry or explicit save while the same photo remains open.
- SS1.F requires desktop and mobile mockup review before adding visible controls. Explain the download cost before prepare. Use a fresh click to open the system sheet. Keep cancellation distinct from success. In save state offer Save Photo. Do not repurpose the existing gallery link button. Include keyboard access, accessible state messages and a quota refresh when changing photographs.
- Isolated SQLite harness with substitute repository models, event persistence and tenant plumbing passed 12 export tests plus 32 prior tests. Eight real Chromium tests used a control fixture, simulated fetch and simulated share targets. Compileall, pyflakes and Node syntax checks passed. Full project regression: python manage.py test apps.galleries.test_ss1_exports apps.galleries.test_ss1_policy apps.social_previews.tests apps.galleries.tests --settings=config.settings_test --noinput. Browser fixture: python -m unittest apps.galleries.ss1_share_browser with Playwright Chromium installed. PostgreSQL concurrent requests, live B2, actual mobile share targets and final UI are unverified.

## SS1.D · Dynamic gallery metadata and canonical links · 2026-12-28

Owner confirmed SS1.C 15/15 and regression 73/73 passed. Base f6a4270f6f11 on feature/ss1-smart-social-sharing. No Commerce changes, migrations, feature activation or manual CI dispatch.

- apps/social_previews/links.py uses DJANGO_PUBLIC_BASE_URL (origin only) or Django's validated request host. Nonlocal gallery links use HTTPS. Keep the established /galleries/g/<uuid>/ address for copying, native share, QR codes, analytics, canonical and og:url. The viewer accepts a cross-origin HTTPS address only when it matches the rendered canonical URL. Preserve authenticated invitation issuance separately.
- apps/core/templatetags/social_preview.py and templates/partials/gallery_social_preview.html use SS1.C's current rendition only for eligible public galleries. No storage or rendering work during metadata lookup. Static artwork covers disabled, pending and stale versions. Omit image tags if artwork is unavailable in the static manifest. Missing files behind valid receipts still need worker reconciliation. Private requests keep existing authentication redirects and neutral metadata where rendered.
- Omit gallery description tags across all destinations. No crawler-specific behavior. WhatsApp recommends nonempty descriptions so preview appearance is unconfirmed. Test public staging URLs with approved fixtures and fresh versions on WhatsApp, Facebook, Messenger, Instagram DM, LinkedIn and iMessage before release. Do not expose real invitations or customer photos.
- Validation used the actual shared partial and five template heads with isolated SQLite and substitute gallery/account models. 24 social preview tests and 8 SS1.B policy tests passed, plus eight Node handler cases, compilation, pyflakes and node --check. Full PostgreSQL regression command: python manage.py test apps.social_previews.tests apps.galleries.test_ss1_policy apps.galleries.tests --settings=config.settings_test --noinput. No live crawlers, B2 or real devices exercised. SOCIAL_PREVIEWS_ENABLED stays off by default. Disabling it keeps static cards. SS1.E is next.

## SS1.C · Private social preview infrastructure · 2026-12-28

The owner reported SS1.B checks clean, 8 policy tests and 65 gallery tests passed. SS1.C starts at 912edfea3423 on feature/ss1-smart-social-sharing. Commerce remains separate.

- apps/social_previews adds a receipt table (0001_initial) independent of gallery migrations. The receipt identifies a private JPEG by UUID and storage namespace. Receipts outlive gallery deletion for retry. Database uniqueness permits one published version per gallery and namespace. No original storage paths or credentials in the public URL.
- Use the gallery hero upload first, then only an explicitly selected, visible, completed, tenant-owned photograph. No automatic newest-photo fallback. Render oriented 1200 × 630 JPEGs below 600,000 bytes without source metadata. Respect crop focal point and zoom, contain mode and preview watermarks. The version assumes immutable source names. Replace covers through the application, never overwrite bytes at a fixed storage key.
- A transaction commit queues generation on the existing derivative dispatcher. Celery uses the media queue when dedicated routing is enabled. New URLs are available via apps.social_previews.service.preview_path(public_id). Anonymous GET/HEAD revalidate policy and source revision, serve private bytes with no-store, or fail closed. Disable CDN caching on this route. Third-party copies cannot be recalled. SS1.D still needs to connect metadata, with a generic fallback for unavailable covers.
- Six-hour reconciliation scans eligible galleries and active receipts in batches of 100 for missed bulk changes, expiry, object loss and orphaned versions. Staged and retired receipts older than two hours are collected in batches of 100. Standard storage deletion does not purge provider-retained historical versions. Monitor task errors, B2 retention, worker memory and reconciliation volume before production.
- Local setup only after approval of the target environment: apply social_previews 0001, then set SOCIAL_PREVIEWS_ENABLED=True for the web process, worker and beat. Restart them together. Run apps.social_previews.tasks.reconcile.delay() once from Django shell for an immediate backfill. The flag defaults off. Disable it and restart to stop delivery and processing. Keep receipts for cleanup. Do not drop the table with private files outstanding.
- Validation: 15 tests passed against isolated SQLite with substitute gallery/account models, local storage and offline B2 adapter checks. Static compilation, pyflakes and isolated migration drift checks passed. Full repository PostgreSQL, live Celery/B2 and browser/platform validation remain pending. Target apps.social_previews.tests, apps.galleries.test_ss1_policy and apps.galleries.tests under config.settings_test. No CI dispatch, merge, production change or metadata activation.

## SS1.B · Sharing policy and privacy foundation · 2026-12-28

Approved after SS1.A at 0b5d4802e3c4. Only feature/ss1-smart-social-sharing. No migration or CI dispatch.

- apps/galleries/sharing_policy.py separates link permission, public disclosure, standard exports and original eligibility. Protected gates and metadata are generic. Public titles require an active shareable gallery. All gallery cards temporarily use static artwork. SS1.C must add a stable, policy-checked social rendition before exposing any cover. No raw or expiring cover URLs in the metadata tag.
- Standard, owner and ZIP downloads render bounded JPEGs (default long edge 3840). Inline media renders a preview (1280). Preview marks apply to previews, All Images marks are embedded in exports and take priority over explicit original access. Expiry suppresses sharing and exports even when automatic viewing lock is disabled. Ordinary files do not require link sharing permission. Existing recipient and tenant checks remain mandatory.
- SS1.E must authorize and scope the photo first, then call sharing_copy (2048), recheck permissions and debit quota atomically before releasing bytes. This renderer is internal and does not grant access or charge quota. No new HTTP endpoint yet. Profile ZIP CPU and temporary storage costs with production-sized albums before release.
- Local isolated Django/Pillow harness passed eight policy and rendering tests plus one rendered gate check. ZIP helper, four JavaScript URL cases, node syntax, compileall and pyflakes passed. No complete repository checkout, PostgreSQL integration or real-device validation here. Run apps.galleries.test_ss1_policy and apps.galleries.tests with config.settings_test before acceptance. Cover owner and invitation paths, revoked access during rendering, malformed images, quotas, legacy ZIP callers and all templates. No merge or deployment.

## SS1.A · Smart Social Sharing discovery · 2026-12-28

Branch `feature/ss1-smart-social-sharing` started from verified dev `44570c9e5b56a7e6bacf0e292f6945556220be6b`. The Commerce branch was separate at 024ec5c54920. No open SS1 head PR at discovery. Static review only. Await owner approval before SS1.B. No functional changes, migration, remote CI dispatch or deployment.

### Existing behavior and boundaries

- config/urls.py and apps/galleries/urls.py expose /galleries/g/<uuid>/ separately from /galleries/access/<token>/. Keep client_gallery_share activity reporting and share_gallery permission in views.py. Share only the stable URL. Never pass invitation URLs, signed media URLs or the browser location to a share target. Keep access_views.py neutral failures and cache controls.
- apps/core/templatetags/social_preview.py already supplies templates/partials/gallery_social_preview.html in Standard Filterable, Story, Masonry, Cinematic and the fallback viewer. It emits a description, gallery name and uploaded cover URL without its own visibility check. The stable gate also prints the name in HTML. A signed-in uninvited visitor may see it. This does not establish anonymous access. Audit login redirects, gate, title, image alt, structured data and body snippets together. Preserve homepage behavior.
- templates/galleries/components/photo_viewer.html and static/js/client_photo_viewer.js share a gallery URL, with a location fallback to remove. Separate Share Gallery, Copy Link, Share Photo Link and Share Photo. A photo link should resolve inside the authorized gallery, handling pagination and hidden or withdrawn photos without exposing a media URL.
- In apps/galleries/views.py the ordinary invited download without size can return source bytes, despite a separate originals permission. Review owner and bulk paths too. Verify the existing download contract with regression tests before changing it. Never reuse an unsized response for sharing. photo_downloads.py resizes but does not render the viewer watermark.

### Proposed implementation and acceptance

1. SS1.B centralizes preview, link and file decisions. Apply tenant integrity, publication, access, expiration, deletion, visibility, ownership and effective invitation rules at request time. Default private/password previews to generic branding. Deny unavailable media. Public previews require sharing enabled. Reuse existing settings first. A preview is public disclosure even when the gallery itself requires login.
2. SS1.C reconciles actual viewer cover selection with card_derivatives.py. Require a permitted explicit cover, otherwise use neutral artwork. Use tasks.py media queue after commit, idempotent versioned processing, focal crop, orientation correction and metadata stripping. Target 1200 × 630 JPEG under 600 KB. Keep B2 private. Expose only the current approved rendition through an HTTPS endpoint that checks policy before delivery. Preserve media_delivery.py signature expiry. Invalidate old versions on changes, hide stale output during regeneration and integrate deletion cleanup. External copies may persist.
3. SS1.D reuses the shared metadata partial with server-rendered absolute URLs. Keep the stable UUID address initially. No crawler privileges. Test WhatsApp-specific share URL without description against standard metadata on real devices before adopting it. A pasted generic URL has no reliable destination signal. Meta recommends a nonempty description. Never add filler or promise a particular rendering.
4. SS1.E prepares a bounded, metadata-stripped, policy-watermarked JPEG after explicit user intent. Recheck authorization, atomic quota and expiry at export. Count one authorized export per operation, not an unobservable delivery. Keep originals off. Use a fresh user gesture for canShare and share with files only. Offer explicit save fallback, never substitute a link. Cancellation is not a delivery.
5. SS1.F–G map workspace, Studio Library and client entry points before UI changes. Obtain desktop/mobile mockup approval, reuse workspace components and introduce only missing controls. Check keyboard, dark/light, responsive layouts and all four designs.
6. SS1.H–I test cross-tenant isolation, private gate HTML, invitation-only access, revoked/expired links, hidden covers, governance changes, concurrent quota, watermark pixels, absence of GPS and original bytes, cancellation, unsupported browsers and cache invalidation. Compare query counts and latency against baseline. No image work during HTML rendering. Test real links on WhatsApp, Facebook, Messenger, Instagram DM, LinkedIn and iMessage with approved test media. Record platform, OS, version and screenshots. Verify Instagram separately. Defer discretionary CI until final acceptance. Rollback should disable new exports and previews while preserving neutral protected metadata and existing access gates.

References: [Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/link-previews), [Apple](https://developer.apple.com/documentation/technotes/tn3156-create-rich-previews-for-messages/), [Open Graph](https://ogp.me/), [Web Share](https://www.w3.org/TR/web-share/).

## Gallery overview modernization · 2026-12-27

Client Access now uses a single tinted invitation expansion with inline reviews and icons for each permission. Disabling downloads clears original-file access in both the UI and save handler. Approval, retention and deletion paths remain unchanged. Isolated browser checks passed. Authenticated acceptance and consolidated CI remain pending.

Gallery Settings keeps all six panels open. Branding and metadata previews are local. Copy link uses the saved stable gallery address. Settings carries through booking, design and Story fields. The three management confirmation forms and server authorization are unchanged. Two template tests and seven isolated browser widths passed. Authenticated acceptance and consolidated CI are pending.

Activity uses an expandable local-date timeline. Only consecutive identified client views on a single filtered page are grouped. All individual timestamps remain available. CSV export and permission scope are unchanged. Seven fixture widths and grouping tests passed. Authenticated acceptance and consolidated CI are pending.

Gallery Analytics now supports 7, 30 and 90 day presets and bounded custom dates. Compare uses the immediately preceding equal-length window with the same gallery, album, device and visitor filters. New indicates a positive count after zero. The four metrics show favorites in place of revenue. Photo sorting applies to the returned top ten. The chart has a daily table fallback. CSV keeps the five daily columns. Isolated browser and reporting fixtures passed. Authenticated acceptance and full CI remain pending.

Branch feature/gallery-overview-modernization from dev 44946dad. The Overview hero uses existing cover delivery and links to Edit Gallery for framing. Quick Actions retains upload, photos and sharing. Manage team opens a keyboard-accessible drawer with the original assignment form and server authorization. Without JavaScript it remains an inline form. Sticky navigation uses a compact section selector on narrow screens. Other gallery sections retain their existing header and actions.

Upload progress is completed photo records divided by total photo records, rounded down. No records display a dash. Undismissed failed uploads link to the queue. Expiration notices use the active time zone and a seven-calendar-day window. Private request and current revision transfer indicators require owner access and existing feature gates. The download setting describes the gallery configuration only. Activity uses the three latest scoped event labels with timestamp fallback. No schema, publishing, ownership, delivery permission, Commerce or live integration changes.

Focused checks used seven isolated Django tests with stub model managers and a Chromium template harness at 320, 390, 768, 1024 and 1440 pixels. Check the real dashboard, permissions, upload counts, saved cover position and assignment POST in the full application before acceptance. Full CI deferred. No merge or deployment.

## Active release checkpoint — IW18 Batch H

IW18 A–G merged via [PR #1204](https://github.com/csbrotherslabs/lumispixel/pull/1204) into dev `28a79a0f587bc94564c77d5a84d935b48a1be0f0`; nine applicable final workflows and twelve jobs passed, expected historical rehearsal skip. Owner approved production release preparation. [Batch H](../operations/iw18-batch-h.md) supersedes the historical pre-merge decision below: `main` `e77e22eedbf9a89bd77abe7d4ab8358222778ff1`, diverged 1966 dev-only / 25 main-only commits; comparison capped, main remote semantic inference contracts and CI target mismatch require reconciliation. Branch `feature/iw18-production-release`; owner merge-tree reported three conflicts (semantic workflow, .gitignore, semantic API), prepared explicit combined resolutions with scratch syntax/static checks; also detected clean-merge CELERY_TASK_ROUTES overwrite hazard, prepared fourth reviewed settings resolution and production routing regression, clarified production environment example and full dev promotion/essential continuity checklist. Integrated merge verified `67fc01f507875ecb7a89f9e276c774def4eb9aa3` (ahead of dev and main, behind 0); owner reported 52+46 targeted SQLite tests and CI definition guard pass, no required acceptance CI launched. Owner verified both production host checkouts on `e77e22e...`, PostgreSQL 18.7 and 122 migrations. H.4/H.5 initiated with actual-source recovery plan; provider isolation, backup/PITR, verified restore and upgrade/rollback, exact candidate CI and all other A/G mandatory gates remain pending. No main merge, production activation, deployment, workflow dispatch or new PR. Production NO-GO.

| Item | Verified state |
| --- | --- |
| dev baseline | `43a3be76613e4f3210cffc6678a626256cee484d`, verified UI refinement merge via PR #1205 |
| IW13 | Merged via [PR #1197](https://github.com/csbrotherslabs/lumispixel/pull/1197); historical evidence in [IW13 Batch E](../operations/iw13-batch-e.md) and PR handover |
| IW14 | Merged via [PR #1199](https://github.com/csbrotherslabs/lumispixel/pull/1199), accepted PR head `ecf517c44af35941366e61eae19bf6e6018c69cf`; 34 targeted local tests owner-reported passing, 12 CI checks independently verified successful, historical migration rehearsal skipped. See [IW14 Batch F](../operations/iw14-batch-f.md) for historical limitations. Growth Intelligence premium follow-up merged via [PR #1200](https://github.com/csbrotherslabs/lumispixel/pull/1200); 9/9 owner local tests and visual approval, 7 applicable CI workflows / 10 jobs independently verified, including PostgreSQL 18, SQLite, Chromium, concurrency and scale; [CI acceptance evidence](https://github.com/csbrotherslabs/lumispixel/pull/1200#issuecomment-7836372901). Full dark mode deferred until after client product addition. |
| IW15 | [PR #1201](https://github.com/csbrotherslabs/lumispixel/pull/1201) confirmed merged. Final accepted head `58164731051890d9238db560733751b85bc3badb`, 12 successful checks, one inapplicable legacy PR1175 rehearsal skipped. [Final Django CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50279108386) independently verified PostgreSQL 18 (job retains historical 16 name), SQLite, Chromium, IW14/IW15 concurrency, migration and scale steps. See [IW15 Batch G](../operations/iw15-batch-g.md) for historical evidence and limitations. No production activation. |
| IW16 | [PR #1202](https://github.com/csbrotherslabs/lumispixel/pull/1202) merged into dev; accepted head `db8d855312033cbf90a4e4838e4986d4ed003e31`. [Final CI](https://github.com/csbrotherslabs/lumispixel/actions/runs/50415995187) PostgreSQL 18, SQLite, Chromium, integration/security, races, synthetic scale and full regression passed; seven successful workflows / ten successful jobs verified, branch-specific PR1175 rehearsal skipped, IW12 baseline comparison step skipped (verify applicability). Historical failures and corrections remain in [Batch G](../operations/iw16-batch-g.md). No production certification. |
| IW17 | [PR #1203](https://github.com/csbrotherslabs/lumispixel/pull/1203) merged; accepted head `8ae14452b5e713fbea721b34d5ebda6d2bc62458`. Seven workflows independently confirmed successful; PR1175 migration rehearsal skipped by branch condition. Historical A–F evidence and remaining gates in [Batch G](../operations/iw17-batch-g.md). Two-user local and short endurance passed; 12-user latency unqualified; synthetic recovery and local collector evidence passed, provider/staging and installed dependency advisory evidence open. No production certification. |
| IW18 | Owner approved A repository deliverables and B; [Batch B](../operations/iw18-batch-b.md): trusted scratch resolved Python scans 44 base/86 visual zero reported advisories (not installed inventory); identical Worker lock high advisory GHSA-37g9-w4hg-h9qr remediated by wrangler 4.171.0, ws 8.23.1; npm post-scan zero, 15/15 Worker tests after scratch Django signing setup. Owner authorized [B.1](../operations/iw18-batch-b1.md); opt-in dedicated Redis atomic reservation and trusted ingress implemented, 26/26 isolated policy/settings tests and 6/6 disposable real Redis tests pass (four processes, 10/16 admission, zero residual keys). Owner consolidated 65 tests: 64 passed, one brittle cache header assertion failure; B.1.9 corrected semantic no-cache assertion and five isolated middleware checks passed. Owner targeted corrected test 1/1 passed (0.835s); 65/65 requested cases have passing reported evidence across prior run and rerun, not a single clean consolidated run. Local regression checkpoint complete; owner continued to [Batch C](../operations/iw18-batch-c.md); repository-only qualification tooling implemented, 28/28 scratch helper/launcher tests pass; full Linux application test and actual staging capacity pending; owner continued to [Batch D](../operations/iw18-batch-d.md): safer local restore wrapper, recovery arithmetic and rollback guidance, 16/16 pure tests and five scoped real scratch PostgreSQL checks passed; provider restore/PITR, worker/media recovery and migration/rollback remain open; owner continued to [E](../operations/iw18-batch-e.md): durable independent relay outbox, optional supervisor templates, 18/18 pure and 1/1 real loopback TLS acceptance passed; actual separate host/provider/alert receipt/dead-man qualification pending; owner continued to [F](../operations/iw18-batch-f.md): two cross-product application tests authored/compiled, 45 representative routes statically verified, 5/5 static tests pass, existing required CI definition intact; owner reported 7/7 local tests in 2.775s OK (local exact SHA/backend not supplied); integrated browser/CI pending; staging/ingress/Redis provider evidence pending; shared mode disabled by default. Effective branch protection, actual deployment/staging, installed dependency and edge controls remain mandatory release gates. Owner authorized G required CI only; [Batch G](../operations/iw18-batch-g.md) consolidated release register and operator handover prepared; final exact candidate CI pending. No deployment. |
| Merge/deployment | IW17 merged by owner authorization; no IW18 merge, deployment, discretionary CI or production activation authorized. Owner explicitly authorized final required CI and PR only. |

## Resume IW18
Read [Batch B](../operations/iw18-batch-b.md), [Batch A](../operations/iw18-batch-a.md), [IW17 G](../operations/iw17-batch-g.md). Owner approved A repository deliverables and B. Read [B.1](../operations/iw18-batch-b1.md); owner authorized B.1, source and isolated tests complete; owner 65-test suite reported 64 passes/one cache assertion failure; B.1.9 corrected test only, owner targeted rerun passed (0.835s). Owner continued to C and confirmed staging is unavailable; [C](../operations/iw18-batch-c.md) repository qualification tooling complete, full app multiprocess and provider evidence pending. PERF-01 HIST/OPEN and PERF-02 HIST/BLOCKED; no capacity claim. Owner continued to [D](../operations/iw18-batch-d.md); repository-only recovery qualification implemented; DR-01 BLOCKED, DR-02 HIST/OPEN, MIG-01 HIST/BLOCKED, MIG-02 BLOCKED. Actual provider and staging evidence pending; no production RPO/RTO claim. Owner continued to [E](../operations/iw18-batch-e.md); repository observability hardening complete, OBS-01 HIST/BLOCKED, actual independent monitoring/receipt/expiry and provider telemetry pending. Owner continued to [F](../operations/iw18-batch-f.md); cross-product tests and static routing audit implemented, INT-01 HIST/OPEN pending app execution and G; owner reported all seven targeted tests passed; separately authorized G final required CI/PR only. [G](../operations/iw18-batch-g.md) handover and release register retain all mandatory gates; production NO-GO pending actual evidence and explicit authorization. Staging shared admission, ingress, installed dependency/provider evidence remain blocked. Preserve all gates; discretionary CI remains frozen; authorized G required gates only. Final evidence on exact candidate PR; no merge or activation.

## Milestone update format
Replace rolling snapshot at meaningful milestones; preserve detailed history in
canonical story records. Record date, scope/non-goals, verified base/branch/
candidate/PR, contracts, exact checks and results/caveats, unresolved risks,
approval, merge and deployment separately. Never include sensitive data or logs.

## Parallel internal sidebar refinement — 2026-12-19

Owner requested more visual separation between internal workspace nav groups only. Based on verified dev `40711a6d2886ab4fb658991c3f8b49bd5fa1fd7e`; isolated feature/internal-sidebar-spacing so IW18 PR #1204 remains unchanged while required CI runs. Existing group order, visible-module filtering, labels, routes, active state, link sizing, scroll/focus and sidebar toggle logic unchanged. In static/css/internal_workspace_components.css use existing 12px margin + 8px padding and subtle existing nav-edge divider before subsequent labeled groups; no divider if limited-role first group is labeled. Collapsed desktop rail uses 16px gap and decorative divider with labels still hidden; mobile uses same expanded group rhythm and existing 44px touch targets. Added assertions to existing apps.internal_ops.iw4_browser_acceptance browser test without relaxing existing 1440x900 no-scroll and mobile/keyboard checks. Source diff reviewed, CSS delimiter check and Python compilation passed; full browser and application unavailable in scratch, local visual/functional acceptance pending. Run `python manage.py test apps.internal_ops.tests_sidebar apps.internal_ops.test_iw16_navigation apps.internal_ops.iw4_browser_acceptance --settings=config.settings_test --noinput` in isolated local test environment with Playwright/Chromium installed. No PR, discretionary CI, merge, or deployment. Before integration compare latest dev after IW18 and retain all active acceptance gates.

### Internal workspace theme harmonization (parallel refinement)

Owner visually approved sidebar and requested all internal pages share the Command Center presentation. [Internal visual standard](../design/internal-workspace-theme.md) records the video reference, CSS-only overlay, scope, contrast arithmetic and acceptance. No functionality changes. Shared theme loaded after internal feature styles; predicates/URLs/data/JS preserved. Six browser modules compile; static source checks pass, actual rendering and regression acceptance pending. Continue the existing parallel refinement branch, not IW18; no CI or merge.

### System Health refinement (parallel UI branch)

Owner approved the dedicated six-tab presentation pass. [Internal visual standard](../design/internal-workspace-theme.md#system-health-premium-refinement--2026-12-19) records the layout, scope and acceptance evidence. Source changes and stronger alignment tests authored; CSS/template structural checks and Python compilation pass; scratch Chromium binary absent and Django unavailable, so actual browser and application qualification pending. No monitoring/data/security functionality changed. No discretionary CI, PR, merge or deployment. Continue on the separate UI branch.

### UI refinement merge acceptance — 2026-12-19

Owner visually approved the changes and authorized merge of the UI-only branch into dev. [PR #1205](https://github.com/csbrotherslabs/lumispixel/pull/1205) opened against verified dev `40711a6d2886ab4fb658991c3f8b49bd5fa1fd7e`; branch was three commits ahead and zero behind. The previous UI commit has a CI-skip marker and no recorded CI runs, so this documentation-only acceptance commit initiates required PR checks without changing implementation. Do not merge until exact-head applicable gates pass. Branch protection inspection returned integration permission denied; no bypass or release certification. IW18 PR #1204 remains separate; its required checks completed on its existing head (historical rehearsal skipped), and integration against updated dev must be verified before its merge. No production activation.

PR #1205 first CI blocked at collapsed rail geometry (reported 2.875px versus minimum 16px in Operations/Intelligence/Governance). Source correction restricts anchor transitions to paint properties and disables them in reduced motion; original threshold retained and live-toggle check added. [Correction details](../design/internal-workspace-theme.md#collapsed-rail-acceptance-correction--2026-12-19). Source checks passed; required exact-head CI pending, no merge/deployment. IW18 untouched.

### IW18 G.9 integration acceptance checkpoint — 2026-12-20

Original [PR #1204](https://github.com/csbrotherslabs/lumispixel/pull/1204) head `3f36b92a1d183a0e91b3f399856a18f87f1c8e64` had nine applicable workflows and 12 applicable check jobs successful, historical PR1175 skip inapplicable. UI PR #1205 merged into dev `43a3be76613e4f3210cffc6678a626256cee484d` with seven workflows/ten checks successful including collapsed sidebar and System Health browser acceptance. New clean GitHub test merge verified with updated dev and IW18 parents; integrate its tree into the existing IW18 feature branch, preserving both documentation histories. [G.9](../operations/iw18-batch-g.md#g9--final-ci-evidence-and-integration-requalification-2026-12-20) records prior CI and required new qualification. No IW18 merge into dev or production activation; all mandatory production NO-GO gates retained.

### Premium gallery library — 2026-12-21

Feature branch `feature/premium-gallery-cards` from verified dev `7a6c2ade6a0894178086d59afe2b4ce688b91343`; unrelated backmerge PR #1209 remains open at discovery. Warm ivory card, assigned photographer names and filter, permission-aware contextual actions, fresh empty draft duplication and explicit unpublish implemented. Existing archive and dashboard table layouts retained with photographer identification. No migrations or environment changes. Targeted source syntax passed; Django integration/browser acceptance pending (no checkout or Django in connector runtime). No PR or remote CI, merge, or deployment authorized. See [design record](../design/premium-gallery-library.md).

Gallery library confirmation refinement: approved warm modal with single real preview, deduplicated bulk summary, scoped deletion/archive/unpublish confirmation and cancel-preserved selection; Node syntax and isolated DOM-double logic passed, Python tests parse. Chromium unavailable (missing executable), Django not installed; targeted real browser and application tests pending. No server-side mutation contract change, unrelated modal changes, PR, CI or deployment.

- Premium gallery cards: approved multi-client avatar group (first three + overflow), scoped CRM photo fallback, explicit photographer column, and aligned 50% identity and metadata dividers. Added targeted render and browser regression tests; execution pending in the dev environment. No schema or environment change; CI remains frozen pending visual acceptance.

- Premium gallery cards: 960px-max signed WebP covers, dedicated photo `card` variant, original fallback removed in grid/list, local scoped derivative-only route, backfill and deletion lifecycle updated. Requires corresponding media Worker deployment and photo/cover backfill before release acceptance; CI/deployment not authorized in this change.

- Corrected 960px derivative generation to current gallery cover only. Cover-specific backfill, dev-only bounded audit/explicit cleanup command, and targeted coverage added. Existing photo derivative keys plus Cloudflare card protocol stay compatible. Full Django tests and actual dev audit/apply remain pending; do not apply until dev writers are stopped and audit reviewed. No production changes.

- Premium gallery card regression correction: consuming the local FileResponse via Django's test client already closes it; removed duplicate manual close and asserted response/stream closure. Owner reported PostgreSQL connection closed during next test setup; this test-only fix preserves all authorization and response assertions. Targeted suite rerun pending.

- Gallery edit cover preview: fixed blank current cover in framing and live preview by using the library's private cover selection and derivative URL; no generation or storage changes. Added focused regression tests; Django runtime validation pending. No merge, PR, production deployment, or discretionary CI.

- PR #1210 browser CI regression: update the isolated live-preview fixture to supply the resolved `current_cover_url` context, matching the edit view. Preserve all crop geometry, screenshot, zoom, positioning and replacement assertions. Owner reported 11 premium gallery tests passed. Browser rerun pending; no product-code or delivery change.

- PR #1210 PostgreSQL CI: update the legacy IP4 directory contract to require the signed `card` derivative (960px), verify its variant-bound signature and selected photo path, and forbid the removed original proxy fallback. The earlier framing browser and semantic gates passed. No production or application-code change; required CI rerun pending.

### Photographer website mobile refinement — 2026-12-21

New feature from verified dev `50c7e9c10a3ac701120d52d123a3e6ed3b0f7d44` (PR #1210 merged); branch `feature/photographer-website-mobile-responsive`. All six shared themes receive native mobile menu, contained hero photography, compact mobile content and full-card marketing theme rail. Preserve published data, permissions, existing media URLs and desktop layout. No migrations or env settings. Python compile, JS syntax and structural CSS/template checks pass; real Chromium executable missing and Django unavailable in scratch, so new browser and publication checks remain pending. See [mobile design record](../design/photographer-website-mobile.md). No PR, remote CI, merge or production activation.

- Second mobile refinement (2026-12-22 CST): owner approved compact sample
  disclosure, redundant demo copy removal, expandable service descriptions,
  contained 16:9 film, shorter spacing, active-only review cards and compact
  metrics across the six themes. Published authored content and desktop
  layouts remain intact. Strengthened browser and publication regressions;
  Python compilation and structural CSS/template checks pass. Django/Chromium
  execution remains pending in the dev environment. No migrations, environment
  changes, PR, remote CI, merge or deployment.

- Third mobile refinement (2026-12-22 CST): compact, non-sticky single-row
  marketing theme toolbar with back chevron, centered theme name and Demo
  badge across all six themes. Fixed generic mobile column behavior with a
  scoped grid; existing link target/accessibility and desktop/published
  contracts unchanged. Browser matrix extended; Python compilation and
  structural template/CSS/link checks pass. Real browser/Django acceptance
  remains pending. No PR, CI, merge or deployment.

- PR #1211 browser CI correction: owner log reported seven intermittent
  toolbar center mismatches and two theme rail start/stretch failures.
  Restore rail start alignment, preserve full-card snap behavior, and measure
  toolbar geometry atomically before anchor navigation with all original
  pixel tolerances intact. Added computed alignment/snap assertions.
  Python compile, CSS contract and synthetic Node geometry helper checks
  passed; actual browser acceptance pending required CI rerun. No schema,
  environment, merge or deployment changes.

### Client gallery reaction dock — 2026-12-22 CST

Owner approved Option A (unified floating charcoal panel) after reporting
that production gallery access and invitation email delivery worked.
Development-only branch `feature/gallery-unified-reaction-panel` from verified dev `acc516e3e7e28025ad5575e441296698d4d5bfb6`.
Standard, Story, Masonry and Cinematic share the revised client photo action
stylesheet; semantic search uses the same dock and retains 44px row targets.
Single dark 90%-opaque surface, white counters and non-favorite icons, visible
keyboard focus and filled red favorite state; preserve desktop hover/focus and
always-visible touch behavior. Full-size rows are 44px tall; tiles at most
180px wide use compact 36px rows, with bounded scroll for short tiles.
No template, authorization, action/analytics, migration, provider, or
production configuration changes. Existing dedicated photo viewer unchanged.
Extended gallery browser acceptance in `apps/galleries/test_tiled_watermarks.py`.
Scratch Python compile, shared stylesheet/template/permission-marker checks, and
computed worst-case white counter contrast (13.2:1 over white) passed; Chromium
launch failed because the executable is missing, so actual responsive and
keyboard browser acceptance remains pending. Owner visual validation and all
required CI gates precede any merge. No PR, CI dispatch or production deployment.

- Owner reviewed the first development screenshot and selected the refined
  unified panel. On the same feature branch, increase regular rows to 50px,
  icon size to 22px, icon/count gap to 5px, edge inset to 9px and panel radius
  to 16px; soften separators and shadow. Compact tiles retain 36px rows,
  a 3px gap and 5px inset, and search retains its 44px minimum row height.
  The original dark surface, count contrast, interaction and permission
  contracts remain unchanged. Expanded browser assertions for actual tile
  size, spacing, icon consistency and edge geometry. Scratch Python compile
  and CSS structural checks passed. Browser acceptance still pending because
  Chromium is unavailable in scratch. No PR, remote CI, merge or deployment.

- Owner reported insufficient visual differentiation. Increase regular dock to 68px width, 60px rows, 26px icons, 14px counters and 12px inset; strengthen separators. Preserve compact tile rules and interaction contracts. Updated browser geometry expectations; actual browser and cache verification remain pending. No CI dispatch, merge or deployment.

- Owner requested slightly taller reaction rows, unchanged icon/count gap and centered favorite control. Regular rows now 66px; normalize form width, padding and centering and center icon/count wrappers. Compact dimensions retained. Browser assertions now check common horizontal centerline. Browser validation pending; no CI dispatch, merge or deployment.

## Client dashboard / ownership checkpoint — 2026-12-23

Draft PR #1218, feature/gallery-hover-regression. Dashboard archive/library implementation committed at f95e3e99; local migration and acceptance unverified. C.4.1 explicit ownership schema and read-only policy foundation added; see [ownership contract](GALLERY_OWNERSHIP.md). No ownership mutation or deletion approval exposed. Targeted tests authored, not executed. No manual CI dispatch or merge.

C.4.1 owner-reported five tests passed (0.383s). C.4.2 initial nomination/acceptance endpoints and UI added, validation pending; see ownership contract. No manual CI or deployment.

C.4.2B: owner-reported foundation 5/5 passed (0.176s). Added default-off ownership mutation gate, scoped roster, transactional inbox notices and six workflow tests (unexecuted). Email and browser acceptance pending. No manual CI or deployment.

C.4.2B owner-reported 11/11 passed (2.280s). C.4.3 initial guest access removal committed; three new tests pending, broader access and concurrency qualification outstanding. See ownership contract.

C.4.3 owner-reported 14/14 passed. C.4.4A request foundation committed, migration 0047 and three tests pending. No actual ownership removal or transfer enabled.

C.4.4A owner-reported 17/17 passed. C.4.4B replacement consent committed, migration 0048 and five tests pending. Execution remains disabled; no manual CI or deployment.

C.4.4B owner-reported 22/22 tests passed (6.211s). C.4.4C governed review/withdrawal/atomic roster change implemented on existing draft PR #1218 branch from 01af7a65. Migration 0049 adds terminal request state and pending-only uniqueness; existing inbox/audit and gallery revision lock reused. 11 functional cases and one row-lock race authored, Python compile passed; full app not available in scratch and migration/test/real PostgreSQL/browser acceptance pending. See [ownership contract](GALLERY_OWNERSHIP.md#c44c--governed-review-withdrawal-and-atomic-execution-2026-12-23). Default-off guard remains, no merge, deployment or discretionary CI; C.4.4D account-erasure/deletion interlock next only after local acceptance.

C.4.4C owner-reported 34/34 passed (15.687s). C.4.4D approved scope: case intake, dependency assessment and hard-delete interlocks, preserve IW13 referral only and defer irreversible full-account erasure until retention policy approved. Implemented account-erasure classification, scoped gallery dependency evidence, protected photographer-gallery FK, email credential deletion guard and pending intake versus acquisition interlocks. Migrations galleries 0050 and internal_ops 0042; 13 targeted additional cases authored, source checks pass; Django/migration/real PostgreSQL/browser acceptance pending. No merge, production activation or discretionary CI. See [ownership contract](GALLERY_OWNERSHIP.md#c44d--account-erasure-intake-and-hard-delete-interlocks-2026-12-23). C.5 ordinary gallery deletion governance next after local acceptance; full-account erasure execution remains separate.

C.4.4D owner-reported local ownership run: 38 tests, one setup error (missing seeded Free plan following `TransactionTestCase` flush), no assertion failures. Corrected per-test Free plan and Executive department fixtures without changing runtime code or weakening either concurrency test. Repeat ownership discovery (38 cases) and account/IW13 acceptance. No discretionary CI, merge or deployment.

C.4.4D owner-reported local acceptance: 38/38 ownership tests passed (28.845s) and 28/28 account erasure/settings/IW13 tests passed (20.588s) after fixture correction `2d440086`. Total 66/66; targeted local acceptance complete, no release certification. C.5 discovery on existing draft PR #1218: identified archive (including order-backed soft-delete), bulk, detail, and standard admin deletion paths; durable cleanup ledger must be reused, activity cascade is not sufficient for retained approval evidence. Proposed C.5.1–C.5.6 sequence and invariants recorded in [ownership contract](GALLERY_OWNERSHIP.md#c5--governed-gallery-deletion-discovery-and-proposed-boundaries-2026-12-23). Pending owner decision on genuinely unowned legacy gallery deletion. No runtime changes, migration, CI dispatch, merge or deployment.

C.5.1 (2026-12-23) on draft PR #1218 from `64467b08`. Added default-off shared-gallery request intake, requester withdrawal, roster-change invalidation, durable event history and gallery activity in one transaction. Migration galleries 0051. Python compilation and ten isolated Django/SQLite harness cases passed with simplified dependencies. Full-project migration, PostgreSQL and local regression acceptance pending. See [ownership contract](GALLERY_OWNERSHIP.md#c51--gallery-deletion-request-lifecycle-and-audit-foundation-2026-12-23). No voting or destructive execution enabled. Existing deletion routes unchanged, unowned-gallery policy still open. No discretionary CI, merge or deployment.

C.5.1 owner-reported local acceptance 88/88 (10 + 38 + 40). C.5.2 on draft PR #1218 from 290f97e4 adds explicit per-owner decisions, immediate rejection, unanimous transition to review and migration galleries 0052. Both flags remain off by default. Isolated PostgreSQL 22/22 and SQLite 21 passed with one expected skip using simplified dependencies. Full-project acceptance pending. See [ownership contract](GALLERY_OWNERSHIP.md#c52--owner-decisions-and-unanimous-consent-2026-12-23). No execution authority, discretionary CI, merge or deployment. C.5.3 concurrency and withdrawal safeguards next after acceptance.

C.5.3 (2026-12-23), draft PR #1218 from b59f0c86. Owner supplied 22/22/40 successful test counts for C.5.2, with ownership 38 still unconfirmed. Added consent revocation, stale roster handling, protection against revision rollback on ordinary saves and galleries migration 0053. Isolated PostgreSQL 33/33 plus three repeat passes of four races, SQLite 29 passed and four skipped. Full-project acceptance pending (33 + 38 + 40). See [ownership contract](GALLERY_OWNERSHIP.md#c53--ownership-revision-and-consent-withdrawal-2026-12-23). C.5.4 execution safeguards remain outstanding. Flags stay off by default. No discretionary CI, merge or deployment.

C.5.3 owner-reported 111/111 local acceptance (33 + 38 + 40). C.5.4 draft PR #1218 from 7d04d871 adds independent photographer decline, date setting, explicit retention clearance, protected execution and legacy bypass guards. Never-owned galleries retain existing studio deletion. Migration galleries 0054. Execution defaults off. See [ownership contract](GALLERY_OWNERSHIP.md#c54--photographer-review-retention-and-governed-execution-2026-12-23). Isolated PostgreSQL 47/47 plus 3 repeat passes of five races. SQLite 42 passed, five skipped. Full project including dashboard tests pending (47 + 38 + 43). No discretionary CI, activation, merge or deployment. C.5.5 UI next after local acceptance.

### C.5.5 — Client and photographer gallery deletion management (2026-12-23)

C.5.4 owner acceptance passed 128/128. Added role-scoped controls, approval progress, retention review, confirmed execution and private receipt on the existing ownership flow. See [gallery ownership](GALLERY_OWNERSHIP.md). No migration or flag activation. Isolated PostgreSQL 55 passed, SQLite 50 passed with five skips, Chromium 16 state/width checks in a simplified shell. Full Windows acceptance pending (55 + 38 + 43). C.5.6 integrated security, concurrency and browser validation follows local acceptance. Discretionary CI frozen. No merge or deployment.

### C.5.6 — Integrated gallery deletion acceptance (2026-12-23)

C.5.5 owner acceptance passed 136/136 at c10a9c84. Added receipt verification, eight security/concurrency tests and three explicit live Chromium scenarios. [Gallery ownership](GALLERY_OWNERSHIP.md) records coverage, limitations and commands. Isolated PostgreSQL 63 passed plus 3 × 8 repeat races, SQLite 55 passed with eight expected skips, Chromium 3 passed in a simplified shell. Full Windows acceptance pending (63 + 38 + 43 + 3). No flags changed, migration, discretionary CI, merge or deployment.

### C.5.6 browser correction (2026-12-23)

Windows 144/144 non-browser tests passed at 4383a6f3. Fixed client theme startup and gridless portfolio initialization after two Chromium failures. Isolated Chromium 3/3 with shared assets and two additional grid/slider checks passed. Full Windows browser rerun pending. See [gallery ownership](GALLERY_OWNERSHIP.md). CI freeze and activation restrictions unchanged.

### C.5 local acceptance — 2026-12-23

Owner-reported Windows results complete the [gallery deletion](GALLERY_OWNERSHIP.md) test plan. 144 regression tests passed at 4383a6f3 and all three Chromium tests passed after the 34df84c6 fix (51.248s). Next scope is C.6 asset-level safeguards. Discretionary CI remains frozen. No feature activation, merge or deployment.

### C.6.1–C.6.6 — Asset-level deletion and content protection (2026-12-23)

Consolidated batch from 79e4edfe. Guarded studio and ORM deletion paths, scoped C.5 consent to selected photos or albums, protected live storage references, and retained reversible organization. Migration galleries.0055_asset_scope required. Asset removal defaults off. See [gallery ownership](GALLERY_OWNERSHIP.md) for upgrade boundaries, inventory and test commands. Isolated PostgreSQL 89/89 and Chromium 4/4 with simplified surrounding services. Owner-reported Windows test acceptance passed 174/174 for the fac420f3 candidate (19 asset, 63 gallery deletion, 38 ownership, 50 storage and governance, 4 Chromium). Discretionary CI frozen. No feature activation, merge or deployment.

### C.7.1–C.7.6 — Integrated qualification (2026-12-23)

Consolidated work from ec52effb. Protected retention across archive, restore and stale edits, checked durable cleanup collision handling, added privacy-safe hold feedback, integrated races, Chromium coverage and a read-only check_gallery_governance preflight. [Qualification and handover](GALLERY_OWNERSHIP.md) records recovery steps and activation boundaries. Isolated PostgreSQL 103 passed, three repeats of three races passed, Chromium 5 passed. Owner-reported Windows acceptance at 661f861c passed 189/189. Strict local preflight found no blockers, all five counts zero and all four flags disabled. C.7 local qualification is complete. Release checks remain pending. No new migration. Discretionary CI frozen. No activation, merge, deployment or irreversible account erasure.

### C.8.1–C.8.8 — Controlled activation and end-to-end acceptance (2026-12-23)

From 3f8dc944 on draft PR #1218. Added a separate local settings profile, strict ownership checks and form parsing, scoped nominations, responsive client controls, final-owner referral guidance, stage rollback tests and Chromium ownership journeys. See [the local runbook](GALLERY_OWNERSHIP.md) for Windows acceptance and rollback. No migrations or ordinary settings changes. Governed execution stays off in the profile. No irreversible personal erasure, production activation, discretionary CI, merge or deployment.

Isolated PostgreSQL harness passed 112 tests. Chromium passed seven journeys and both ownership journeys passed again after the closed-nomination correction. The harness uses a reduced application shell, notification doubles, a synthetic settings import and an extracted account row. The owner subsequently reported 200/200 Windows tests passed and a clean ordinary-settings preflight with all flags off and all counts zero. See [C.8 Windows evidence](GALLERY_OWNERSHIP.md). Local SHA, system check and migration drift output were not supplied. Manual local rehearsal, rollback verification and release checks remain pending.

### C.8 manual UAT environment correction (2026-12-23)

Ordinary development used B2 and a non-loopback pooled database. The operator confirmed creation of a separate lumispixel_uat database. The [dedicated UAT procedure](GALLERY_OWNERSHIP.md) uses explicit isolation, existing local PostgreSQL credentials, separate media and a guarded one-time account command. No change to ordinary settings or schema. The reduced PostgreSQL harness passed 114 tests. A separate smoke check with project account models and Django authentication verified all three logins and repeat refusal. Full Windows migrations, local provisioning and manual journeys remain pending. No production activation, discretionary CI, merge or deployment.

### C.8 manual UAT upload correction (2026-12-23)

From 63c436cc. Repaired local upload routing and isolated signed display delivery after repeated multipart initiation 502s. [Validation and restart](GALLERY_OWNERSHIP.md) cover the local queue and B2 regression. Reduced PostgreSQL harness passed 114 regressions and three upload checks including Chromium. A second run verified background thumbnail, preview and card generation. Windows acceptance and full application checks pending. No schema change, production activation, discretionary CI, merge or deployment.

### C.8 upload test isolation (2026-12-23)

Corrected the Free storage allowance fixture after the Windows queue GET failed. [Upload acceptance evidence](GALLERY_OWNERSHIP.md) records the prior quota stub and reproduction with real quota checks. Reduced harness passed 4/4 in each order. Windows rerun pending. Test and documentation changes only. Discretionary CI frozen.

### C.8 multipart acceptance (2026-12-23)

Windows upload acceptance passed 4/4. Updated three outdated multipart test mocks and verified 14/14 in a reduced PostgreSQL harness. [Windows multipart rerun](GALLERY_OWNERSHIP.md) and manual acceptance remain pending. No runtime changes or discretionary CI.

### C.8 client management experience (2026-12-23)

From 5dda940c. Owner reported 14/14 Windows multipart tests passed. Redesigned the client [ownership page and shared gallery cards](GALLERY_OWNERSHIP.md) with role-aware controls. Reduced PostgreSQL harness passed 114 checks and Chromium passed eight journeys. The new card journey passed again with open-request checks. Both client scripts passed node --check. Full Windows UI acceptance pending. No migration or activation. Discretionary CI frozen, no merge or deployment.

### C.8 gallery keyboard regression (2026-12-23)

Fixed shared account dropdown focus theft and scoped Escape to the active gallery disclosure. [Reproduction and evidence](GALLERY_OWNERSHIP.md) include eight passing reduced browser tests. Owner-reported Windows browser verification passed 8/8 in 139.225 seconds. Resume manual owner and guest acceptance. No activation, discretionary CI, merge or deployment.

### C.8 client gallery card refinement (2026-12-23)

Moved gallery actions to the title row and photographer and studio fields to [Gallery details](GALLERY_OWNERSHIP.md). Added a light Ownership & access button and single-column phone layout. Reduced Chromium suite passed 8/8. Windows rerun and manual review pending. Production activation and discretionary CI remain disabled. No merge or deployment.

### C.8 tablet gallery regression (2026-12-23)

Reproduced and fixed the [768 px footer mismatch](GALLERY_OWNERSHIP.md), added layout diagnostics and respected reduced motion on client pages. Reduced browser suite passed 8/8 with theme imports. Windows confirmation pending. No activation, discretionary CI, merge or deployment.

### C.8 gallery actions dialog (2026-12-23)

[Shared card dialog](GALLERY_OWNERSHIP.md) and tighter title spacing. After a post-restore timeout, explicit navigation waits and early disclosure handling were added. Reduced PostgreSQL/Chromium rerun passed 8/8 in 73.972s. node --check static/js/client_dashboard.js passed. Windows review pending. No activation, discretionary CI, merge or deployment.

### C.8 gallery modal loading (2026-12-23)

[Modal initialization](GALLERY_OWNERSHIP.md) updated for early interaction and cached assets. Reduced client card test passed in 10.806s, isolated early-open check and JS syntax passed. Windows confirmation pending. No activation, CI dispatch, merge or deployment.

### C.8 anchored gallery actions (2026-12-23)

[Card popover](GALLERY_OWNERSHIP.md) replaces the modal on dashboard and library. Reduced Chromium test_client_card_actions_and_ownership_layout passed in 11.325s and node --check static/js/client_dashboard.js passed. Windows review pending. No CI dispatch, merge or activation.

### C.8 gallery icon colors (2026-12-23)

[Popover icon styles](GALLERY_OWNERSHIP.md) verified with computed colors for owner and guest. Reduced Chromium test_client_card_actions_and_ownership_layout passed in 8.114s. No permission, activation, CI or deployment changes.

### C.8 client gallery library (2026-12-23)

[All galleries](GALLERY_OWNERSHIP.md) now has a compact header, status links, responsive toolbar and vertical cards. Reduced Chromium suite passed 9/9. JS syntax and Python compilation passed. Windows and real-cover review pending. No migrations, activation, discretionary CI, merge or deployment.

### C.8 library pagination (2026-12-23)

[Gallery library](GALLERY_OWNERSHIP.md) removed centering. Isolated Django template and Chromium checks covered 0, 1, 2 and 13 results at five widths. Browser module compiled. Integrated Windows rerun pending. No activation, CI dispatch, merge or deployment.

### C.8 ownership page redesign

[Client ownership](GALLERY_OWNERSHIP.md) responsive summary and expandable actions implemented. Isolated template and Chromium checks, JS syntax and Python test compilation passed. Full Windows browser suite and real cover review pending. No production activation, discretionary CI, merge or deployment.

### Ownership page card grouping

[Ownership card layout](GALLERY_OWNERSHIP.md) verified in isolated Django/Chromium checks at five widths and pending action checks. Browser module compiled. Full Windows acceptance pending. No CI dispatch, merge or production change.

### Client gallery and content deletion

[Thumbnail picker and pending review](GALLERY_OWNERSHIP.md) implemented. Isolated Django/Chromium rendering passed at 320, 390, 768, 1024 and 1440 px using synthetic preview data. Python compilation and JavaScript syntax passed. Integrated PostgreSQL, real thumbnail delivery and Windows acceptance remain pending. No activation, CI dispatch, merge or deployment.

### Ownership browser fixture and fragment navigation

[Regression notes](GALLERY_OWNERSHIP.md). Isolated Chromium checks passed at five widths with delayed script loading and open and closed deletion states. Python compilation passed. Full Windows PostgreSQL browser suite pending. No activation, merge, CI dispatch or deployment.

### Removal preview dialog

[Preview and selection separation](GALLERY_OWNERSHIP.md) verified with isolated Chromium at 320, 390, 768, 1024 and 1440 px using synthetic previews. Node syntax and Python compilation passed. Integrated database and real media acceptance pending. No CI dispatch, merge or deployment.

### All galleries card layout

[Library grouping](GALLERY_OWNERSHIP.md) passed isolated Chromium checks at five widths with 0, 1, 2 and 13 galleries. Browser module compiled. Windows integration pending. No CI dispatch or deployment.

### Client library responsive width

[Shared dashboard width](GALLERY_OWNERSHIP.md) verified with isolated Chromium layout comparisons at ten widths from 320 to 1680 px. Python browser tests compiled. Integrated Windows validation pending. No activation or CI dispatch.

### Client dashboard refresh (C.8)

Compact responsive activity links and two mutually exclusive inline search panels with Escape dismissal. Saved photos counts distinct account-linked favorite events for eligible photos, downloads counts recorded download events, both scoped to accessible galleries. Anonymous activity is excluded. No change to gallery cards or feature defaults. Isolated template and Chromium smoke checks at 320, 390, 768, 1024 and 1440 px passed. Pending local PostgreSQL integration gate: python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2

C.8 discovery styling — selected controls use a blush highlight, with instructions and actions in a shaded panel. Isolated Chromium tested both availability states and event input alignment at five widths. Full Django browser run pending.

### Photographer invitation ownership review

Client Access now handles review in expanded Client Invitations rows with pending counts, motion-aware signals and targeted notification links. Isolated Django template / Chromium checks passed at 320, 390, 768, 1024 and 1440 pixels for all three states. Run apps.galleries.deletion_browser_acceptance against local PostgreSQL for the integrated gate. No feature activation or migrations.

Client Invitations alignment — fixed action and signal tracks, first-line checkbox alignment. Isolated Chromium passed at five widths with and without indicators. Integrated browser test updated.

### C.8 — gallery and content review in Client Invitations

Integrated studio review for photos, albums and galleries, with combined counts, status indicators and review notifications. Isolated template/Chromium checks covered pending, retained and executable layouts at five widths and photo preview dismissal. Added integrated coverage to apps.galleries.deletion_browser_acceptance. Local Django/PostgreSQL regression and manual acceptance remain pending. No migration or flag change.


### C.8 — final acceptance candidate, 2026-12-24

Manual synthetic acceptance passed through 6H per owner. Reviewed a936293e on PR #1218. Updated the redirect regression while retaining private receipt and denial coverage. See GALLERY_OWNERSHIP.md for scope. Required CI and integrated acceptance remain unverified until green on the candidate. No merge or deployment.

### C.8 integrated regression corrections

The 135 focused tests passed on cb007aed. Both previously failing browser cases passed. The IW15 rehearsal now verifies the 0042 successor and restores current migration leaves. One client card position comparison sampled across a scroll and now compares the same edges synchronously. Isolate the remaining private media fixtures and target the current commit dispatcher in scheduling tests following the full SQLite run. Final qualification requires a clean rerun on the new head.

## Gallery workspace refresh — 2026-12-24

Feature branch `feature/gallery-client-access-store-and-photographer-links` from dev `70f6a463`. Pending integrated validation and owner review.

- Client Access includes section navigation and local invitation filters. Verify search, reset, live status changes and the existing consent and retention controls with an expanded invitation.
- Use Photos after upload for review, cover selection and organization. Retouch externally and upload a separate copy today. Reserve Photos → Preview → Edit for future non-destructive adjustments. Keep original replacement protections intact.
- Store previews the saved active physical catalog under financial view permissions. Verify draft, empty, expired and enabled states and cross-studio isolation. Client access still requires gallery access, purchase permission and an enabled, unexpired store with eligible products. Preview creates no order and provides no checkout.
- Verify published website buttons in all four designs, client cards and ownership details. Unpublished names remain text.
- Isolated template and Chromium checks covered 320, 390, 768, 1024 and 1440 px. Run the Django gallery, dashboard and client suites in the complete checkout before acceptance.

### AI Photo Discovery placement

Gallery AI Tools now owns the existing discovery component and script. Client Access links directly to it. The standalone panel supplies its own CSRF token. Gallery creation, discovery endpoints, account permissions, consent and indexing rules are unchanged. Exercise desktop and mobile navigation, unavailable settings, semantic opt-in and opt-out, and the disabled facial control before release.

### Client Access A–F — desktop and mobile

Single page without local tabs. Gallery visibility radios use native form association with the later permissions form. Keep invitation, confirmation and review forms independent. The invitation form stays inline without JavaScript. Permissions and sharing use native disclosure elements. The existing Photos shortcut opens protection. Access expiration does not modify retention. No new password configuration or changes to authorization, consent, storage or production flags.

Isolated Chromium checks with fixture data at 320/390/768/1024/1440 covered invitation dialog, filter, row expansion, removal cancellation, visibility submission data, expiration shortcuts, discard and disclosure layout. Before acceptance run the Django workspace and gallery suites including apps.galleries.test_workspace_refresh. Verify real signed previews, live invitation refresh, QR sharing, ownership and removal reviews with isolated UAT accounts. CI deferred.

Client Access follow-up — Permissions and Sharing default open across widths. Above 900px the invitation list scrolls independently with sticky column headings and keyboard focus. Mobile cards remain in normal page flow. Individual review actions remain on demand.

Client Access visual correction — Scope typography and table sizing to the gallery access panel. Test with workspace base CSS loaded. A fixed 68px cell height caused the following client to intercept expanded actions on tablets. Isolated Chromium checks including opening and canceling a removal confirmation passed at 320, 390, 768, 900, 901, 1024, 1440 and 1920px. Check signed media, real data and full browser UAT separately.

Client Access sizing and Store print permission — Removed the independent width cap and reduced heading weights. Store now owns the gallery print purchase permission with gallery and financial update checks. Access saves only its own permission fields. Existing values carry over without migration. Isolated browser measurements matched both navbar edges at eight widths. Isolated SQLite handler checks covered stale access saves, enable, disable and malformed requests. Integrated role and PostgreSQL tests remain pending.

Client invitations follow-up — Inline email entry and the header dialog share one form. Show a neutral placeholder between review signals and explain disabled nomination states. Maintain the existing owner acceptance, authorization and confirmation paths. Verify active and pending client nomination, registered owner review, disabled ownership and unsent invitations under UAT before release.

## Ordinary gallery activation — 2026-12-24

[Deployment and rollback](GALLERY_ACTIVATION.md) supersedes the ordinary local off default for the verified local PostgreSQL profile only. Production ceiling remains off. Six isolated policy tests passed. Separate synthetic settings imports verified local ownership only, off rollback, locked production, UAT review and test defaults. Integrated PostgreSQL preflight, browser acceptance and CI remain pending. No deployment.

### Normal local gallery workflows — 2026-12-24

Supersedes the ownership-only local default above. The verified local profile without an explicit stage enables ownership, transfer, gallery deletion requests, selected asset requests and both execution paths. Production remains locked off. Seven policy tests and eight synthetic settings imports passed. No actual deletion was performed. Run the strict preflight and integrated PostgreSQL acceptance locally. See [activation and rollback](GALLERY_ACTIVATION.md).

Read-only access diagnostic — see GALLERY_ACTIVATION.md. The local eligibility predicate is shared with startup. No changes to activation policy or execution gates.

### Development PostgreSQL pool and B2

Optional per-user registration supports the normal dev workspace using dedicated remote resources. See [setup and rollback](GALLERY_ACTIVATION.md). Nine policy tests passed, plus synthetic settings and registration checks including changed pool and production bucket rejection. Live registration and strict ledger preflight must run in the target development environment. No production activation, migration or external deletion.

### Client Access — independent development ownership

The named TLS development pool can enable ownership even when gallery media safety checks block deletion. No storage configuration, deletion criteria or nomination handlers changed. The diagnostic distinguishes deletion-only blockers. See [activation and rollback](GALLERY_ACTIVATION.md). Test with the real development server and an eligible verified client before acceptance.

Ten activation tests, isolated Django template checks and Chromium nomination checks at 320, 390, 768, 900, 901, 1024, 1440 and 1920px passed. No nomination was sent. Integrated database validation remains pending.

### Development request review and retention

Ordinary settings now disable permanent execution unconditionally. The existing development pool supports ownership, gallery and selected-content requests and retention review with no storage changes. See [activation and rollback](GALLERY_ACTIVATION.md). Ten policy tests passed. Isolated template and browser checks covered review controls and retention dates at five widths. Four isolated execution attempts were rejected before mutation. Integrated PostgreSQL and end-to-end checks remain pending.

### Client Access review indicators and invitation sizing — 2026-12-24

Photographer review triggers the tab and invitation indicators even during retention. Pending consent remains a waiting state. Execution and storage policy are unchanged. Desktop measures the first 20 matching clients including expanded details. Mobile retains page scrolling. Isolated Chromium checks covered 1, 19, 20 and 21 matches, responsive layouts and animations. Integrated database browser tests remain pending.


### Gallery navigation alert — 2026-12-24

The Client Access light sits outside the upper right corner with extra space for the pulse. Isolated Chromium checks covered active and inactive tabs from 320 to 1536 pixels. Review rules and navigation spacing between tabs are unchanged.

### Gallery workspace navigation — 2026-12-24

Visible tabs share spare width with centered labels and retain their intrinsic minimum width for horizontal scrolling. Isolated Chromium checks passed for five widths with Store visible or hidden and Client Access active or inactive, including review light placement and keyboard access to Settings on narrow screens.


### Photos workspace — 2026-12-24

Photos now has a responsive grid, selection toolbar and temporary individual and batch previews. No image writes, new endpoints or activation changes. The existing controller still handles search-scoped selection and mutations. Isolated Django rendering and Chromium checks covered five widths, keyboard access, selection, cancellation, previews, guide expansion and empty results. Live authenticated gallery tests, PostgreSQL regression and CI remain pending.

### Gallery Store A–G — 2026-12-24

- A. Legacy products, variants, discount usage and orders remain gallery records. The existing client route offers print browsing only.
- B. Migration 0056_gallery_catalog adds two nullable JSON configurations and four independent studio library tables. No backfill. Apply the migration before serving the new code. Keep the schema and take a backup before any downgrade. Reverting to legacy readers could show a different assortment, so pause published catalogs before rollback.
- C–D. Studio owners open Studio library from Store to add a price list, products, optional percentage promotions and presets. Gallery editors select compatible lists, save a draft and preview. Price lists supply the currency for new stores. Existing stores retain their currency. Publishing requires both print access and an explicit eligible catalog. Digital access remains independent.
- E. Only reusable studio products and promotion assignments can be copied by an owner from another accessible published configuration. Local products, permissions, dates, messages and orders stay isolated. Promotion assignment is metadata until checkout exists.
- F. Paid revenue and average use recorded paid/completed orders. Orders are paged five at a time. Studio preview uses the saved draft in preference to the published catalog. Public reads ignore drafts.
- G. Isolated SQLite migration and model tests used substitute account/gallery fixtures. Browser checks rendered the Store at 320, 390, 768, 1024 and 1440 px, including preset application, filtering, clear/select shown, cancel, form payload, and the separate library at 320 px. No real storage, checkout or production writes. Run python manage.py migrate --plan and python manage.py test apps.galleries.test_gallery_commerce apps.galleries.test_workspace_refresh --settings=config.settings_test --noinput in the full project. PostgreSQL, authenticated integration, live image storage and CI remain pending.

### Gallery Store alignment — 2026-12-24

Updated the gallery-only template, CSS and JavaScript to show the product chooser alongside the setup stack, with mobile actions and empty-catalog guidance. Isolated Chromium checks covered configuration at 320, 390, 768, 1024 and 1440 px, product filtering and cancellation, submitted fields, and empty galleries at 320, 390 and 1440 px. Node syntax passed. No schema or authorization changes. Authenticated integration pending.

### Gallery photo merchandising — 2026-12-24

Store preset empty state now links to the separate owner library and keeps the disabled Apply preset label legible. Save catalog-only, all client-ready photos including future uploads, or selected IDs in existing catalog JSON. Store no signed URLs. Recheck visibility, status and studio/gallery scope at read time. Print previews are illustrative and do not grant file or checkout access. Isolated Django and Chromium checks covered photo eligibility, watermarked catalog rendering, selection and form payload at five widths. Full database, live storage and authenticated tests remain pending.


### Gallery feature acceptance candidate — 2026-12-24

Application head `2ebbcdd058d1adf2bbc22c7a6abee12c9e1d5443` compared with dev `70f6a463ddc362680c6941e6d533d51710c25cc9`, 21 ahead and zero behind. This evidence-only update starts final PR qualification. Verify the resulting PR head and current base before merge.

- Python compilation and changed JavaScript syntax passed. All ten gallery activation tests passed.
- Isolated Chromium checks passed for the 20-client boundary, responsive ownership and retention controls, navigation with and without Store, individual and batch preview, keyboard cancellation, mobile product picker, preset payload, empty state and the Studio library. SQLite checks used substitute account and gallery fixtures for the new migration, publication, stale state, cross-studio filtering, photo eligibility and watermark rendering.
- Full repository PostgreSQL, browser, migration, reliability and CI gates require green results on the PR. No production activation or external commerce calls. Migration 0056 is required before serving. Preserve existing order history and pause affected catalogs before rolling readers back. Merge remains subject to owner approval.


### Gallery PR #1219 — Client Access regression
- The first CI run exposed an outdated watermark confirmation and save-bar test. Cover cancel, accept, unchanged permissions, explicit save and discard without a POST. Native reset must restore inputs before recalculating the preview and unsaved changes.
- Passed the focused isolated Chromium reproduction, Client Access layout checks, eight isolated template tests and script syntax validation. Full PR checks must run on the corrected revision.


### Gallery PR #1219 — photographer delivery journey
- Update the browser journey to select private visibility through the associated radio label, enable permissions, save via the sticky bar and invite using the named email form. Verify persisted private access and all four permissions before checking encrypted outbox delivery.
- Isolated Chromium passed the control interactions against the current template and workspace styles. The full PostgreSQL journey and remaining CI gates require confirmation on this revision.


### Gallery PR #1219 — database regression assertions
- The first PostgreSQL suite reported two stale markup expectations in 2,611 tests. Preserve contextual count checks and album screen-reader headings. Verify the gallery's visible heading with its accessible association and require both download controls without a print toggle in Client Access.
- Checked the new assertions against the failing HTML and compiled the test modules. Revalidate both databases and browser flows on the new head.

### Gallery workspace — shared cover and Overview layout

All ten sections share the cover hero, navigation and content shell. Analytics retains its GET report and CSV route and directs gallery actions to the workspace. Overview restores the original Quick Actions rows and separates sections with dividers. The hero uses one scoped upload aggregate per HTML render. Team, transfer and request details stay on Overview.

Focused verification used nine isolated Django tests, Chromium Overview fixtures at 320/390/768/1024/1440px and shared navigation checks for ten tabs with stubbed dependencies and tab bodies. Integrated application acceptance and full CI remain pending.

### Gallery workspace — dark hero and Client Access signal

Shared navy/burgundy hero, outlined secondary controls and light metrics. Keep the review signal inside the tab strip and mirror it on the collapsed mobile selector when Client Access is hidden. Reduced motion keeps a steady dot. Existing review conditions and permissions remain unchanged.

Nine isolated Django checks passed. Chromium fixture checks covered five Overview widths and all ten tabs at 1440/390/320px with the invitation stylesheet, simulated attention, expanded/collapsed navigation and reduced motion. Integrated acceptance and full CI pending.

### Gallery Overview — section styling

Five Overview sections use a neutral tint, medium radius and 16px spacing within the shared shell. Badges and secondary actions use the workspace surface. Dark mode uses the existing page token. No behavior or permission changes.

Nine isolated Django tests and Chromium fixture checks at 320, 390, 768, 1024 and 1440px passed, including computed section styles and overflow. Full CI deferred to consolidated acceptance.

### Gallery Photos — borderless toolbar and thumbnail styling

Scoped the changes to #photo-studio in the gallery shell. Retained the parent border, dark hero, selected outlines and focus styles. The grid accounts for the new inset and gutters while continuing to use the thumbnail size variable. No album, upload, access or action logic changes.

Isolated Chromium rendering with Photos and photo card templates, stub URLs and sample data checked alignment, overflow and styles at 320/390/768/1024/1440/1625px. Checked focus, selection and CSS size variable changes. Live slider interaction and integrated acceptance remain pending. Full CI deferred.

### Gallery Albums — responsive library

The Albums tab uses gallery-wide visibility totals as filter links, keeps the server-side search, sort, pagination and authorized covers, and retains the existing action menu and confirmation form. A single result uses a wide row on desktop. Multiple results default to a 3/2/1-column grid. The optional grid/list choice is stored per user in this browser, with a grid fallback if storage is unavailable.

Isolated checks passed for 11 Django tests, JavaScript syntax, Chromium fixtures at 1440, 1024, 768, 390 and 320px, empty/single/multiple states, layout persistence and isolation, and action menu visibility. End-to-end data, mutations and consolidated CI remain pending.

### Client Access — expanded gallery sections

Five independent sections start open. The invitation dialog uses the existing form and falls back to inline entry without JavaScript. The invitation list separates request signals from invitation state. Review navigation uses the existing authorized review controls. The split permissions and protection sections retain a single settings form, dirty tracking, discard, validation reveal and the public-access warning. No POST handler, gallery scope, ownership, removal, invitation delivery or sharing policy changes.

Focused verification used 13 isolated Django tests, JavaScript syntax checking, and Chromium fixtures at 1440, 1024, 768, 390 and 320px. Checked drawer, review navigation, public warning, discard, collapsed date validation and serialization, watermark control state, and no-script fallback. Fixtures substituted routes, QR output and review data. Real delivery, persisted mutations, governance workflows, QR scanning and full CI await consolidated acceptance.

### Client Access — compact protection controls

Restored the two-card reference layout, with inline date rows, shortcuts on focus, one-line watermark density controls and a clickable preview. Existing date fields, defaults confirmation, locking and save contracts remain. Checked 13 isolated tests and five Chromium fixture widths, including shortcut selection, clear, zoom, validation and fallback. Full CI deferred.

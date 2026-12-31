# SS1.B gallery navigation and sharing

The home link uses core:index. Signed-in pages load the account panel separately from galleries:gallery_account with no referrer, no caching and no gallery identifier. The dashboard template controls workspace access and POST sign-out. If the request fails, the avatar links to Account Settings.

## Release checks

1. Run the required dev and main checks on the proposed commits. Chromium exercises the native API with simulated recipients. Apply social_previews migrations 0004_gallerypassword and 0005_engagement_visibility before serving this branch. Verify with `python manage.py migrate --check`. No new environment variable is needed for the stabilization fixes. Deploy templates and collected static assets together. Keep SOCIAL_PREVIEWS_ENABLED=True and start with SOCIAL_PHOTO_EXPORTS_ENABLED=False.
2. On a test host, check Standard, Story, Masonry, Cinematic, fallback, print store and search at desktop and phone widths. Check signed-out, invited, owner and revoked sessions. Confirm the home link and account avatar, switcher, permissions, logout and back navigation. Inspect account responses for private/no-store. No invitation token should appear in the shared URL.
3. Copy and scan a public gallery link. Check title and cover on a fresh chat. A private link must require access and expose no client title or image to anonymous crawlers. Link previews depend on the receiving app. Photo links open the selected photo under existing access checks and can show a gallery-level link card.
4. Enable SOCIAL_PHOTO_EXPORTS_ENABLED only on the test host first. Review social watermark preferences, especially preview-only galleries where the exported JPEG can be unwatermarked. Use the delivered gallery with an authorized account. Photographer design previews and viewers without download rights are unsuitable for a file test.
5. On iOS Safari and Android Chrome use a consented test image and a second recipient. Verify Share photo sends one JPEG with no URL or caption. Check orientation, maximum edge of 3,840 px at JPEG quality 90, no upscaling of smaller photos, no EXIF and expected watermark. Test cancellation, slow response, saving, expired access and exhausted quota. Opening the dialog and copying links should cost zero downloads. One accepted export consumes one client download even if the share sheet is subsequently cancelled. Reuse the current file for retry.
6. Before live enablement record device, OS, destination app, candidate SHA and outcomes without private data. Enabling photo exports applies to all policy-eligible galleries. Verify live and ready, preview delivery and account sign-out after rollout.

## SS1.F.1–F.6 local qualification · 2026-12-30

- F.1 — Run the Chromium matrix in apps.galleries.ss1_ui_browser. Standard, Story, Masonry, Cinematic and fallback use preview and delivered template contexts at 320, 375, 390, 430, 768, 1024 and 1440 px. Check title and description controls, long credits, eight albums, engagement, empty state and distinct share and QR triggers. Live mobile and permission tests exercise actual gallery requests.
- F.2 — Run apps.galleries.test_ss1_exports, ss1_share_browser and test_engagement_toolbar. Check one file, 30 distinct entries, 31 rejected, download accounting and idempotent receipt reports. A share records a reported handoff. It cannot confirm delivery by an external app.
- F.3 — Verify anonymous, invited, owner and revoked permissions, quota, visibility, password replacement and signed media variants. Empty galleries omit search. Populated galleries must use the appropriate public or invited endpoint.
- F.4 — Run deletion_browser_acceptance and the gallery ownership and asset-removal suites on disposable PostgreSQL. Verify approval progress, stale requests, transfers, retention and preservation of originals on album removal.
- F.5 — Compare page query counts before and after adding 2,000 visible photos. Verify personal filtering on 2,003 photos, disk rollover past 8 MiB using synthetic parts, stream closure and search timeout handling. These are local regression checks. Production throughput and external worker capacity remain unmeasured.
- F.6 — Check Django, migration drift, migration plan, forward and reverse migration on a disposable copy, static collection and whitespace. Run directory tests by path with --pattern to avoid the apps.galleries.tests module name collision. Keep hosted CI and merge deferred until acceptance. F.7 requires physical devices and external recipients as outlined above.

## SS1.F.7 manual review closed — 2026-12-31

The project owner authorized CI and closed the remaining manual checklist. Desktop Client Access recordings showed change tracking, confirmation, discard, refresh cancellation, save and restoration. The final independent reload, mobile functional retest and remaining gallery, physical-device and external-recipient checks without recorded results are waived for CI entry. They remain unverified. Merge and deployment require separate approval.

## SS1.F.7 device retest

Deploy the settings templates and matching static assets together. No schema change for this refinement. At phone width, use Details, Experience and Access with a modified description. Section jumps should retain edits without prompting. Check framing against the delivered cover at the same viewport, including rotation, contain and zoom. A long expanded description can increase the delivered hero height.

On both Edit Gallery and Client Access, change a field, try another workspace link, then keep editing. Verify the value survives. Check Escape, Discard, refresh and Back separately. Confirm an intentional discard restores the saved state, a valid save proceeds without a second prompt, and a rejected save remains editable. Mobile operating systems can terminate pages without firing unload events.

## Recovery

Disable SOCIAL_PHOTO_EXPORTS_ENABLED, restart affected web processes and verify export requests are rejected while gallery previews still work. For navigation or gallery regressions restore the previous application revision with matching static assets. Files already exported cannot be recalled by revoking gallery access.

Keep both additive migrations in place during application rollback. Reversing them destroys password records and visibility preferences. Restore a verified backup if a schema rollback is necessary and verify protected galleries remain restricted before reopening access.

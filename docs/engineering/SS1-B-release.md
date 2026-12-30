# SS1.B gallery navigation and sharing

The home link uses core:index. Signed-in pages load the account panel separately from galleries:gallery_account with no referrer, no caching and no gallery identifier. The dashboard template controls workspace access and POST sign-out. If the request fails, the avatar links to Account Settings.

## Release checks

1. Run the required dev and main checks on the proposed commits. Chromium exercises the native API with simulated recipients. No database migration or new environment variable is needed. Deploy templates and collected static assets together. Keep SOCIAL_PREVIEWS_ENABLED=True and start with SOCIAL_PHOTO_EXPORTS_ENABLED=False.
2. On a test host, check Standard, Story, Masonry, Cinematic, fallback, print store and search at desktop and phone widths. Check signed-out, invited, owner and revoked sessions. Confirm the home link and account avatar, switcher, permissions, logout and back navigation. Inspect account responses for private/no-store. No invitation token should appear in the shared URL.
3. Copy and scan a public gallery link. Check title and cover on a fresh chat. A private link must require access and expose no client title or image to anonymous crawlers. Link previews depend on the receiving app. Photo links open the selected photo under existing access checks and can show a gallery-level link card.
4. Enable SOCIAL_PHOTO_EXPORTS_ENABLED only on the test host first. Review social watermark preferences, especially preview-only galleries where the exported JPEG can be unwatermarked. Use the delivered gallery with an authorized account. Photographer design previews and viewers without download rights are unsuitable for a file test.
5. On iOS Safari and Android Chrome use a consented test image and a second recipient. Verify Share photo sends one JPEG with no URL or caption. Check orientation, maximum edge of 3,840 px at JPEG quality 90, no upscaling of smaller photos, no EXIF and expected watermark. Test cancellation, slow response, saving, expired access and exhausted quota. Opening the dialog and copying links should cost zero downloads. One accepted export consumes one client download even if the share sheet is subsequently cancelled. Reuse the current file for retry.
6. Before live enablement record device, OS, destination app, candidate SHA and outcomes without private data. Enabling photo exports applies to all policy-eligible galleries. Verify live and ready, preview delivery and account sign-out after rollout.

## Recovery

Disable SOCIAL_PHOTO_EXPORTS_ENABLED, restart affected web processes and verify export requests are rejected while gallery previews still work. For navigation or gallery regressions restore the previous application revision with matching static assets. Files already exported cannot be recalled by revoking gallery access.

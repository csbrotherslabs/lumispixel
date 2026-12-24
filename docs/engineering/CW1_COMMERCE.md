# CW1 — Commerce workspace

Owner approved CW1.A and B–I on 2026-12-24. Target dev via feature/commerce-workspace-catalog-pricing-and-presets. No production activation or merge authority.

## B–C • Access and catalog

Commerce uses the photographer shell, owner guard, financial visibility and existing studio selection. The previous commerce/library/ GET redirects and previous create forms still post. Existing financial and gallery checks continue at Gallery Store. No new tier restrictions, staff grants or subscription changes. Never infer management access from gallery membership.

Apply galleries.0057_commerce after 0056 before serving new readers. Quiesce catalog writes during migration. One reusable product and standard variant per existing studio offer, no merging by name. Preserve legacy offer IDs, images and preset links. Confirm counts, links, currency and price against a backup. Existing shared publications capture migration-time public terms. Inspect published_catalog.review_required for unresolved selections. Earlier unrecorded values cannot be recovered. Historical gallery orders and original photos are untouched.

Back up before upgrading. Prefer forward correction. Reversing 0057 removes new product, variant, cost, event and preset metadata and pauses version 2 publications. Do not resume older readers on new categories or offers until reconciled. Restore a verified backup for full fidelity.

## D–E • Commercial terms

Costs are per list and variant. Use manual, fixed, percentage or target margin pricing. Target rounding goes upward to cents. Other rules round half up. No FX. Gross profit excludes fees, tax and shipping. The price preview signature binds actor, studio and submitted terms for fifteen minutes. Confirmation recomputes amounts, serializes on the studio row and checks the event revision. Invalid or replayed edits do not overwrite newer data. Clients never receive costs.

Presets group active offers in one list. One suggested default per studio through serialized commands. Archived presets stay out of new selections. Duplicated products start as drafts without live prices. Promotions and lab/digital preferences do not authorize settlement, fulfillment or delivery.

## F–H • Gallery and experience

Review preset prices before Apply preset, select all eligible or specific photos, save a draft, then preview using the existing protected store. New personalized products require eligible photographs at publication. Prior products retain catalog-only behavior. Apply does not grant print access. Publication requires independent gallery, financial, scheduling and print permission checks. Live eligibility and withdrawal override snapshots. Studio price changes require review before republication. The snapshot applies to shared studio inventory. Legacy local store products retain their original reader.

Inventory pages contain 24 records. Editor options and Gallery Store still load available studio selections. Benchmark large studios before release. Commerce uses the existing workspace components and gallery controls. Approved sketch unavailable for comparison.

## I • Acceptance and owner walkthrough

Local evidence uses synthetic fixtures and a simplified workspace shell, not a complete project environment. SQLite and PostgreSQL 16.2 migration 0056 → 0057, model drift, backfill, rollback, scoped mutations, signed pricing, publication and withdrawal passed. Two PostgreSQL writers produced one save and one stale conflict. Eleven isolated tests passed with substitute account/gallery fixtures. Chromium exercised eight rendered states at 320, 390, 768, 1024 and 1440 pixels, including selection, drawers and preset application. Python compile and Node syntax checks passed.

Run python manage.py makemigrations --check --dry-run, python manage.py migrate --plan and python manage.py test apps.galleries.test_commerce_workspace apps.galleries.test_gallery_commerce apps.galleries.test_workspace_refresh --settings=config.settings_test --noinput against the full checkout. Require exact-head CI including ownership, deletion, tenant, reliability and browser regressions. Verify authenticated navigation, keyboard focus, image storage, performance and approved design before signoff.

1. As owner add an active canvas, upload a product image and create a 16 × 20 variant.
2. Add a USD list. Preview cost 40 and margin 60%. Expect 100 selling price and 60 gross profit. Confirm.
3. Create a default wedding preset. Verify another studio cannot access any of these records.
4. Open a published gallery. Review and apply the preset, select photos, save draft, preview, then check independent print access and publication. Checkout must remain unavailable.
5. Change the studio price to 120. Verify existing client publication still shows 100. Reapply and explicitly confirm the reviewed price to republish.
6. Hide a photo, withdraw a product, revoke access and pause the store. Confirm each restriction is enforced. Check order history and original media remain intact.

### Acceptance follow-up · PR #1220

First candidate 2dab705f6 passed clean migration, drift, database contracts and Personal gallery browser checks. PostgreSQL ran 2,617 tests with three new Commerce rendering errors. A hand-built access object omitted the studio needed by the shared navigation processor. The revised tests use the production StudioAccess class and owner/manager roles. No application authorization or test assertions were relaxed. Require fresh exact-head results.

Additional isolated evidence with CSRF middleware and simulated owner: 390 and 1440 px HTTP journeys created a product, variant and list, reviewed and confirmed pricing, then previewed a default preset. Chromium layout checks with all 22 shell stylesheets passed at the five widths. Adding 100 products and matching offers held configuration view query counts at 5 catalog, 4 pricing and 5 preset queries, excluding shell processors. These measurements do not bound editor or gallery chooser payloads.

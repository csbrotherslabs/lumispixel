"""Explicit Chromium gate. Run separately with config.settings_test on a local test database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connections
from django.test import Client, override_settings
from django.urls import resolve, reverse
from django.utils import timezone

from apps.billing.models import Plan
from apps.internal_ops.iw3_fixtures import assert_test_database
from apps.internal_ops.models import Department
from .models import Gallery, GalleryClientOwner, GalleryDeletionRequest
from .deletion_test_fixtures import DeletionFixtures


@override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True, GALLERY_DELETION_REQUESTS_ENABLED=True,
                   GALLERY_DELETION_EXECUTION_ENABLED=True)
class DeletionBrowserTests(DeletionFixtures, StaticLiveServerTestCase):
    def setUp(self):
        assert_test_database()
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        super().setUp()
        self.cookies = {}
        for user in (self.owner, self.other, self.studio):
            client = Client()
            client.force_login(user)
            self.cookies[user.pk] = {"name": settings.SESSION_COOKIE_NAME, "url": self.live_server_url,
                                     "value": client.cookies[settings.SESSION_COOKIE_NAME].value}
        self.owner_url = reverse("galleries:ownership_review", args=[self.invite.pk])
        self.other_url = reverse("galleries:ownership_review", args=[self.second.pk])
        self.studio_url = reverse("galleries:ownership_roster", args=[self.gallery.pk])
        self.errors = []

    def visit(self, browser, user, url, *, javascript=True):
        context = browser.new_context(java_script_enabled=javascript, reduced_motion="reduce")
        context.add_cookies([self.cookies[user.pk]])
        context.route("**/*", lambda route: route.continue_()
                      if route.request.url.startswith(self.live_server_url + "/") else route.abort())
        page = context.new_page()
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.assertEqual(page.goto(self.live_server_url + url).status, 200)
        return page

    def layout(self, page):
        panel = page.locator("#gallery-deletion")
        self.assertTrue(panel.is_visible())
        for width in (1440, 1024, 768, 320, 390):
            with self.subTest(width=width, url=page.url):
                page.set_viewport_size({"width": width, "height": 900})
                self.assertTrue(panel.evaluate("""el => {
                    const rect = el.getBoundingClientRect();
                    return rect.left >= 0 && rect.right <= innerWidth &&
                           el.scrollWidth <= el.clientWidth + 1 &&
                           getComputedStyle(el).display === 'grid';
                }"""))

    def submit_form(self, page, label, *, name=None, date=None, expected=200):
        section = page.locator("#gallery-deletion details").filter(
            has=page.get_by_text(label, exact=True).and_(page.locator("summary, summary strong, summary > span")))
        summary = section.locator("summary")
        # Reloading a #gallery-deletion receipt can already expand the request.
        summary.focus()
        if section.evaluate("el => el.open"):
            summary.press("Enter")
            self.assertFalse(section.evaluate("el => el.open"))
        summary.press("Enter")
        form = section.locator("form")
        self.assertTrue(form.is_visible())
        self.assertTrue(summary.evaluate("el => getComputedStyle(el).outlineStyle !== 'none'"))
        self.assertFalse(form.evaluate("el => el.checkValidity()"))
        if name is not None:
            form.locator('[name="gallery_name"]').fill(name)
        if date is not None:
            form.locator('[name="retention_until"]').fill(date)
        for checkbox in form.get_by_role("checkbox").all():
            checkbox.check()
        self.assertTrue(form.evaluate("el => el.checkValidity()"))
        self.layout(page)
        with page.expect_navigation() as navigation:
            form.get_by_role("button").click()
        self.assertEqual(navigation.value.status, expected)

    def test_two_owners_stale_studio_form_and_private_execution_receipt(self):
        from playwright.sync_api import sync_playwright
        self.gallery.photographer.onboarding_completed = True
        self.gallery.photographer.save(update_fields=["onboarding_completed"])
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = timezone.localdate() - timedelta(days=1)
        self.gallery.save(update_fields=["retention_type", "retention_until"])
        with patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async") as dispatch, \
                sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            owner = self.visit(browser, self.owner, self.owner_url)
            self.submit_form(owner, "Request gallery deletion")
            self.assertIn("0 of 2", owner.locator("#gallery-deletion").inner_text())
            self.submit_form(owner, "Approve deletion")
            other = self.visit(browser, self.other, self.other_url)
            self.assertIn("1 of 2", other.locator("#gallery-deletion").inner_text())
            self.assertNotIn(self.owner.email, other.locator("#gallery-deletion").inner_text())
            self.submit_form(other, "Approve deletion")
            studio = self.visit(browser, self.studio, self.studio_url)
            self.assertIn("2 of 2", studio.locator("#gallery-deletion").inner_text())
            self.submit_form(other, "Withdraw my approval")
            self.submit_form(studio, "Delete gallery permanently", name=self.gallery.name, expected=404)
            dispatch.assert_not_called()
            owner.reload()
            self.submit_form(owner, "Request gallery deletion")
            self.submit_form(owner, "Approve deletion")
            other.reload()
            self.submit_form(other, "Approve deletion")
            studio.goto(self.live_server_url + self.studio_url)
            action = studio.locator('#gallery-deletion form:has(input[name="gallery_name"])').get_attribute("action")
            review = resolve(action)
            self.assertEqual(review.url_name, "review_gallery_deletion")
            self.submit_form(studio, "Delete gallery permanently", name=self.gallery.name)
            self.assertEqual(studio.url, self.live_server_url + reverse("photographer_workspace:all_galleries"))
            notice = studio.locator("[data-app-alert]").filter(has_text="Gallery deleted. Media cleanup is queued.")
            notice.wait_for(state="visible")
            notice.wait_for(state="detached", timeout=15000)
            studio.reload()
            self.assertEqual(notice.count(), 0)
            receipt = self.live_server_url + reverse("galleries:deletion_receipt", args=[review.kwargs["request_id"]])
            self.assertTrue(studio.goto(receipt).ok)
            self.assertTrue(studio.get_by_role("heading", name="Gallery removed").is_visible())
            self.assertEqual(owner.goto(receipt).status, 404)
            dispatch.assert_called_once_with(retry=False)
            browser.close()
        self.assertEqual(self.errors, [])
        self.assertFalse(Gallery.objects.filter(pk=self.gallery.pk).exists())
        self.assertCountEqual(GalleryDeletionRequest.objects.filter(gallery_public_id=self.gallery.public_id)
                              .values_list("status", flat=True), ["revoked", "executed"])

    @override_settings(GALLERY_DELETION_REQUESTS_ENABLED=False)
    def test_request_kill_switch_hides_both_panels(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            for user, url in ((self.owner, self.owner_url), (self.studio, self.studio_url)):
                page = self.visit(browser, user, url)
                self.assertTrue(page.locator(".gd-shell h1").is_visible())
                self.assertEqual(page.locator("#gallery-deletion, .gd-form").count(), 0)
            browser.close()
        self.assertEqual(self.errors, [])
        self.assertFalse(GalleryDeletionRequest.objects.exists())

    def test_native_forms_guest_isolation_and_retention(self):
        from playwright.sync_api import sync_playwright
        future = (timezone.localdate() + timedelta(days=7)).isoformat()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            guest = self.visit(browser, self.other, self.other_url, javascript=False)
            self.assertEqual(guest.locator("#gallery-deletion").count(), 0)
            owner = self.visit(browser, self.owner, self.owner_url, javascript=False)
            self.submit_form(owner, "Request gallery deletion")
            self.submit_form(owner, "Approve deletion")
            studio = self.visit(browser, self.studio, self.studio_url, javascript=False)
            self.assertIn("Retained indefinitely", studio.locator("#gallery-deletion").inner_text())
            self.assertEqual(studio.locator('[name="gallery_name"]').count(), 0)
            self.submit_form(studio, "Set retention date", date=future)
            self.assertIn("Deletion is blocked", studio.locator("#gallery-deletion").inner_text())
            self.assertEqual(studio.locator('[name="gallery_name"]').count(), 0)
            self.submit_form(studio, "Decline request")
            browser.close()
        self.assertEqual(self.errors, [])
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.retention_until.isoformat(), future)
        self.assertEqual(self.gallery.deletion_requests.get().status, "declined")

    @override_settings(GALLERY_ASSET_REMOVAL_ENABLED=True)
    def test_asset_consent_preserves_gallery_and_album_originals(self):
        from playwright.sync_api import sync_playwright
        from .models import Album, AlbumPhoto
        self.gallery.photographer.onboarding_completed = True
        self.gallery.photographer.save(update_fields=["onboarding_completed"])
        workspace = reverse("photographer_workspace:gallery_workspace", args=[self.gallery.pk]) + "?tab=client-access"
        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = timezone.localdate() - timedelta(days=1)
        self.gallery.image_count = 1
        self.gallery.storage_used = 10
        self.gallery.save(update_fields=["retention_type", "retention_until", "image_count", "storage_used"])
        with patch("apps.galleries.tasks.generate_gallery_photo_derivatives.delay"):
            self.add_original()
        album = Album.objects.create(gallery=self.gallery, name="Portraits")
        photo = self.gallery.photos.get()
        photo_id = photo.pk
        AlbumPhoto.objects.create(album=album, photo=photo)
        with patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async") as dispatch, \
                patch("apps.galleries.card_derivatives.queue_card_refresh"), sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            for kind, label in (("albums", "Portraits"), ("photos", f"Photo #{photo_id}")):
                owner = self.visit(browser, self.owner, self.owner_url)
                if kind == "photos":
                    tile = owner.locator("#remove-photos .gd-item")
                    self.assertEqual(tile.locator("input").get_attribute("value"), str(photo_id))
                    self.assertNotIn("owned.jpg", tile.text_content())
                self.submit_form(owner, "Remove an album" if kind == "albums" else "Remove selected photos")
                self.assertIn(label, owner.locator("#gallery-deletion").inner_text())
                self.assertTrue(owner.locator(".gd-timeline").is_visible())
                self.submit_form(owner, "Approve deletion")
                studio = self.visit(browser, self.studio, self.studio_url)
                self.assertIn(label, studio.locator("#gallery-deletion").inner_text())
                self.assertEqual(studio.get_by_text("Delete gallery permanently", exact=True).count(), 0)
                inline = self.visit(browser, self.studio, workspace)
                self.assertTrue(inline.locator(".lp-tab-attention").is_visible())
                inline.locator(".lp-review-light.is-attention").click()
                scope = inline.locator(f"#invite-actions-{self.invite.pk} #gallery-deletion")
                self.assertTrue(scope.is_visible())
                self.assertIn(label, scope.inner_text())
                self.assertEqual(scope.locator('[name="asset_token"]').first.get_attribute("value"),
                                 studio.locator('[name="asset_token"]').first.get_attribute("value"))
                self.assertEqual(scope.get_by_text("Delete gallery permanently", exact=True).count(), 0)
                if kind == "albums":
                    self.submit_form(studio, "Remove selected " + kind, name=self.gallery.name)
                    self.assertTrue(studio.get_by_role("heading", name="Selection removed").is_visible())
                    dispatch.assert_not_called()
                else:
                    action = scope.locator("details.review-photo-removal")
                    action.locator("summary").click()
                    action.locator('[name="gallery_name"]').fill(self.gallery.name)
                    for checkbox in action.get_by_role("checkbox").all():
                        checkbox.check()
                    with inline.expect_navigation():
                        action.get_by_role("button").click()
                    self.assertIn("tab=client-access", inline.url)
                    notice = inline.locator(f"#invite-actions-{self.invite.pk} [data-selection-removed]")
                    notice.wait_for(state="visible")
                    self.assertIn("1 photo removed.", notice.inner_text())
                    notice.wait_for(state="detached", timeout=8000)
                    self.assertTrue(inline.locator(f"#invite-actions-{self.invite.pk}").is_visible())
                    self.assertNotIn("removal=", inline.url)
                inline.close()
            dispatch.assert_called_once_with(retry=False)
            browser.close()
        self.assertEqual(self.errors, [])
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.photos.count(), 0)
        self.assertEqual(self.gallery.albums.count(), 0)
        self.assertEqual(self.gallery.deletion_requests.filter(status="executed").count(), 2)

    def test_erasure_intake_blocks_execution_and_preserves_decline(self):
        from playwright.sync_api import sync_playwright
        from apps.internal_ops.iw13_governance import submit_privacy_request
        from apps.internal_ops.models import SupportTicket

        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = timezone.localdate() - timedelta(days=1)
        self.gallery.save(update_fields=["retention_type", "retention_until"])
        ticket = SupportTicket.objects.create(requester=self.owner, category="account",
            subject="Private erasure intake", description="Confidential test detail")
        submit_privacy_request(self.owner, kind="account_erasure", ticket_id=ticket.pk)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            owner = self.visit(browser, self.owner, self.owner_url)
            self.submit_form(owner, "Request gallery deletion")
            self.submit_form(owner, "Approve deletion")
            studio = self.visit(browser, self.studio, self.studio_url)
            self.layout(studio)
            panel = studio.locator("#gallery-deletion")
            self.assertIn("Removal is blocked pending review", panel.inner_text())
            self.assertEqual(panel.locator('[name="gallery_name"]').count(), 0)
            self.assertNotIn(ticket.subject, studio.content())
            self.assertNotIn(ticket.description, studio.content())
            self.submit_form(studio, "Decline request")
            owner.reload()
            self.assertIn("Photographer declined", owner.locator("#gallery-deletion").inner_text())
            browser.close()
        self.assertEqual(self.errors, [])
        self.assertEqual(self.gallery.deletion_requests.get().status, "declined")
        self.assertTrue(self.gallery.client_owners.filter(user=self.owner).exists())

    def ownership_action(self, page, label, *, expected=200):
        button = page.get_by_role("button", name=label, exact=True)
        panel = page.locator("details.oa-panel:not([open])").filter(
            has=page.get_by_role("button", name=label, exact=True, include_hidden=True))
        if panel.count():
            panel.locator("summary").press("Enter")
        form = page.locator("form").filter(has=button)
        self.assertEqual(form.count(), 1, label)
        for checkbox in form.get_by_role("checkbox").all():
            checkbox.check()
        for width in (320, 390, 768, 1024, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertTrue(form.evaluate("""el => el.scrollWidth <= el.clientWidth + 1 &&
                el.getBoundingClientRect().right <= innerWidth + 1 && el.getBoundingClientRect().left >= -1"""),
                (label, width))
        button.focus()
        with page.expect_navigation() as navigation:
            button.press("Enter")
        self.assertEqual(navigation.value.status, expected)

    def test_nomination_rollback_acceptance_and_relinquishment(self):
        from config.gallery_uat import stage_flags
        from playwright.sync_api import sync_playwright
        with self.settings(**stage_flags("ownership")), sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            studio = self.visit(browser, self.studio, self.studio_url, javascript=False)
            self.ownership_action(studio, "Nominate as owner")
            guest = self.visit(browser, self.other, self.other_url, javascript=False)
            with self.settings(**stage_flags("off")):
                self.ownership_action(guest, "Accept ownership", expected=404)
                studio.reload()
                self.assertEqual(studio.locator("form[action*='nominate-owner']").count(), 0)
            guest.goto(self.live_server_url + self.other_url)
            self.ownership_action(guest, "Accept ownership")
            self.assertIn("2 registered owners", guest.locator(".gd-shell").inner_text())
            self.ownership_action(guest, "Submit request")
            studio.reload()
            self.ownership_action(studio, "Approve and execute")
            browser.close()
        self.assertEqual(self.errors, [])
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 2)
        self.assertEqual(self.gallery.client_owners.get().user_id, self.owner.pk)

    def test_replacement_withdrawal_stale_review_and_fresh_transfer(self):
        from config.gallery_uat import stage_flags
        from playwright.sync_api import sync_playwright
        with self.settings(**stage_flags("review")), sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            owner = self.visit(browser, self.owner, self.owner_url)
            guest = self.visit(browser, self.other, self.other_url)
            studio = self.visit(browser, self.studio, self.studio_url)
            for withdraw in (True, False):
                owner.reload()
                owner.locator("#transfer-ownership summary").press("Enter")
                owner.locator('input[name="replacement_email"]').fill(self.other.email)
                self.ownership_action(owner, "Propose transfer")
                guest.reload()
                self.ownership_action(guest, "Accept proposed transfer")
                studio.goto(self.live_server_url + self.studio_url)
                if withdraw:
                    self.ownership_action(guest, "Withdraw consent")
                    self.ownership_action(studio, "Approve and execute", expected=404)
                else:
                    self.ownership_action(studio, "Approve and execute")
            guest.reload()
            self.assertEqual(guest.locator(".gd-shell .gallery-role--owner").inner_text(), "Owner")
            browser.close()
        self.assertEqual(self.errors, [])
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 1)
        self.assertEqual(self.gallery.client_owners.get().user_id, self.other.pk)

    def test_client_card_actions_and_ownership_layout(self):
        from config.gallery_uat import stage_flags
        from playwright.sync_api import sync_playwright

        library = reverse("clients:gallery-library")
        dashboard = reverse("clients:dashboard")
        with self.settings(**stage_flags("review")), sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            owner = self.visit(browser, self.owner, dashboard)
            guest = self.visit(browser, self.other, library, javascript=False)
            self.assertTrue(guest.get_by_role("link", name="Back to dashboard", exact=True).is_visible())
            for page, role in ((owner, "Owner"), (guest, "Guest")):
                card = page.locator(".client-hub__gallery-card").first
                self.assertEqual(card.locator(".gallery-role").inner_text().strip(), role)
                self.assertEqual(card.locator(".client-hub__gallery-people").count(), 0)
                toggle = card.locator("summary")
                height = card.bounding_box()["height"]
                toggle.press("Enter")
                self.assertAlmostEqual(card.bounding_box()["height"], height, delta=1)
                actions = card.locator(".gallery-options__list")
                self.assertTrue(actions.is_visible())
                for width in (320, 390, 768, 1024, 1440):
                    page.set_viewport_size({"width": width, "height": 900})
                    metrics = card.evaluate("""el => {
                        const box = el.getBoundingClientRect();
                        const facts = el.querySelector('.gallery-summary').getBoundingClientRect();
                        const badges = el.querySelector('.gallery-labels').getBoundingClientRect();
                        const menu = el.querySelector('.gallery-options__list').getBoundingClientRect();
                        const title = el.querySelector('h3').getBoundingClientRect();
                        const dots = el.querySelector('summary').getBoundingClientRect();
                        const cover = el.querySelector('.client-hub__gallery-cover').getBoundingClientRect();
                        const manage = el.querySelector('.gallery-manage');
                        const open = el.querySelector('.client-hub__gallery-open').getBoundingClientRect();
                        const button = manage.getBoundingClientRect();
                        return {
                            coverOverlap: cover.bottom - dots.top,
                            toggleOffset: dots.left - title.left,
                            rightDelta: dots.right - title.right,
                            centerDelta: dots.top + dots.height / 2 - badges.top - badges.height / 2,
                            rightEdge: menu.right - dots.right,
                            belowGap: menu.top - facts.top,
                            gap: dots.top - cover.bottom,
                            target: Math.min(dots.width, dots.height),
                            menuOverlap: Math.min(dots.bottom - menu.top, menu.bottom - dots.top),
                            titleOverlap: dots.bottom - title.top,
                            background: getComputedStyle(manage).backgroundColor,
                            manageHeight: button.height,
                            openHeight: open.height,
                            viewportOverflow: Math.max(-box.left, box.right - innerWidth),
                            menuOverflow: Math.max(box.left - menu.left, menu.right - box.right),
                            scrollOverflow: el.scrollWidth - el.clientWidth,
                        };
                    }""")
                    with self.subTest(role=role, width=width):
                        self.assertLessEqual(abs(metrics["rightEdge"]), 1, metrics)
                        self.assertLessEqual(metrics["belowGap"], 0, metrics)
                        self.assertLessEqual(metrics["gap"], 8, metrics)
                        self.assertGreaterEqual(metrics["target"], 44, metrics)
                        self.assertLessEqual(metrics["coverOverlap"], 1, metrics)
                        self.assertGreater(metrics["toggleOffset"], 0, metrics)
                        self.assertLessEqual(abs(metrics["rightDelta"]), 1, metrics)
                        self.assertLessEqual(abs(metrics["centerDelta"]), 1, metrics)
                        self.assertLessEqual(metrics["menuOverlap"], 1, metrics)
                        self.assertNotEqual(metrics["background"], "rgba(0, 0, 0, 0)", metrics)
                        self.assertLessEqual(metrics["titleOverlap"], 1, metrics)
                        self.assertGreaterEqual(min(metrics["manageHeight"], metrics["openHeight"]), 38, metrics)
                        self.assertAlmostEqual(metrics["manageHeight"], metrics["openHeight"], delta=1, msg=metrics)
                        self.assertLessEqual(metrics["viewportOverflow"], 1, metrics)
                        self.assertLessEqual(metrics["menuOverflow"], 0, metrics)
                        self.assertLessEqual(metrics["scrollOverflow"], 1, metrics)
                self.assertEqual(actions.locator('[href$="#gallery-deletion"]').count(), int(role == "Owner"))
                self.assertEqual(actions.locator('[href$="#transfer-ownership"]').count(), int(role == "Owner"))
                self.assertEqual(actions.locator('[href$="#remove-access"]').count(), int(role == "Guest"))
            guest.get_by_role("link", name="Remove from my account").click()
            self.assertTrue(guest.locator("#remove-access").is_visible())
            self.assertEqual(guest.locator("#gallery-deletion").count(), 0)
            toggle = owner.locator(".gallery-options summary")
            owner.locator(".client-gallery-name").first.click(position={"x": 2, "y": 5})
            self.assertFalse(owner.locator(".gallery-options__list").first.is_visible())
            toggle.press("Enter")
            owner.keyboard.press("Tab")
            first_action = owner.get_by_role("link", name="View gallery details", exact=True)
            self.assertTrue(first_action.evaluate("el => el === document.activeElement"))
            owner.keyboard.press("Escape")
            self.assertFalse(owner.locator(".gallery-options__list").is_visible())
            self.assertTrue(toggle.evaluate("el => el === document.activeElement"))
            # A second Escape must not redirect focus to a closed account menu.
            owner.keyboard.press("Escape")
            self.assertTrue(toggle.evaluate("el => el === document.activeElement"))
            toggle.press("Enter")
            owner.get_by_role("link", name="Transfer ownership", exact=True).click()
            self.assertTrue(owner.url.endswith("#transfer-ownership"))
            owner.locator("#transfer-ownership[open] input[type=email]").wait_for(state="visible")
            self.assertFalse(owner.locator("#relinquish-ownership form").is_visible())
            for width in (320, 390, 768, 1024, 1440):
                owner.set_viewport_size({"width": width, "height": 900})
                self.assertTrue(owner.locator(".oa-management").evaluate(
                    "el => el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth + 1"))
            owner.goto(self.live_server_url + library)
            owner.locator(".gallery-options summary").click()
            self.assertTrue(owner.locator("details.gallery-options[open] .gallery-options__list").is_visible())
            self.assertEqual(owner.locator("dialog:modal").count(), 0)
            owner.get_by_role("link", name="View gallery details", exact=True).click()
            self.assertTrue(owner.url.endswith("#gallery-details"))
            self.assertEqual(owner.locator("#gallery-details dt").all_text_contents(), ["Photos", "Invited", "Access"])
            self.assertEqual(owner.locator("#gallery-details .gallery-byline strong").inner_text(), "studio@example.test")
            profile = self.gallery.photographer

            def rename_studio():
                try:
                    return type(profile).objects.filter(pk=profile.pk).update(business_name="Test Portrait Studio")
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=1) as executor:
                self.assertEqual(executor.submit(rename_studio).result(), 1)
            owner.reload()
            self.assertEqual(owner.locator("#gallery-details dt").all_text_contents(), ["Photos", "Invited", "Access"])
            self.assertEqual(owner.locator("#gallery-details .gallery-byline strong").inner_text(), "Test Portrait Studio")
            self.assertEqual(owner.locator(".oa-panel[open]").count(), 0)
            self.assertEqual(owner.locator(".oa-overview.lp-card > .oa-heading:has(#oa-title) + #gallery-details").count(), 1)
            self.assertEqual(owner.locator(".oa-overview + .oa-management.lp-card #transfer-ownership").count(), 1)
            back = owner.get_by_role("link", name="View all galleries")
            self.assertTrue(back.is_visible())
            self.assertEqual(back.get_attribute("href"), library)
            owner.evaluate("document.fonts.ready.then(() => true)")
            self.assertTrue(back.evaluate("""link => {
                const a = link.getBoundingClientRect();
                const b = document.getElementById('oa-title').getBoundingClientRect();
                return a.left >= b.right || b.left >= a.right || a.top >= b.bottom || b.top >= a.bottom;
            }"""))
            owner.goto(self.live_server_url + library)
            owner.locator(".gallery-options summary").click()
            with owner.expect_navigation(wait_until="domcontentloaded"):
                owner.get_by_role("button", name="Archive Shared", exact=True).click()
            owner.locator(".gallery-options summary").click()
            with owner.expect_navigation(wait_until="domcontentloaded"):
                owner.get_by_role("button", name="Restore Shared", exact=True).click()
            owner.locator(".gallery-options summary").click()
            owner.get_by_role("link", name="Request gallery deletion").click()
            self.assertTrue(owner.url.endswith("#gallery-deletion"))
            self.assertTrue(owner.locator("#gallery-deletion").is_visible())
            owner.locator("#gallery-deletion .oa-delete[open] form").wait_for(state="visible")
            with self.settings(**stage_flags("ownership")):
                owner.goto(self.live_server_url + library)
                self.assertEqual(owner.locator('[href$="#gallery-deletion"]').count(), 0)
                self.assertEqual(owner.locator('[href$="#transfer-ownership"]').count(), 1)
            with self.settings(**stage_flags("off")):
                owner.reload()
                self.assertEqual(owner.locator('[href$="#transfer-ownership"]').count(), 0)
                self.assertEqual(owner.locator(".gallery-role").inner_text(), "Owner")
            browser.close()
        self.assertEqual(self.errors, [])
        self.assertFalse(self.gallery.deletion_requests.exists())
        self.assertFalse(self.gallery.ownership_relinquishments.exists())
        self.submit()
        response = self.client.get(library)
        self.assertContains(response, "Review removal request")
        self.assertNotContains(response, "Request gallery deletion")
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(library), "Review removal request")

    def test_client_card_library_toolbar(self):
        from playwright.sync_api import sync_playwright

        library = reverse("clients:gallery-library")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            dashboard = self.visit(browser, self.owner, reverse("clients:dashboard"))
            page = self.visit(browser, self.owner, library)
            for width in (320, 390, 699, 700, 768, 1023, 1024, 1440, 1680):
                with self.subTest(width=width):
                    page.set_viewport_size({"width": width, "height": 900})
                    dashboard.set_viewport_size({"width": width, "height": 900})
                    reference = dashboard.locator(".client-hub__galleries").first.bounding_box()
                    actual = page.locator(".library-card").bounding_box()
                    for key in ("x", "width"):
                        self.assertAlmostEqual(actual[key], reference[key], delta=1)
                    columns = page.locator(".client-hub__gallery-grid").evaluate(
                        "el => getComputedStyle(el).gridTemplateColumns.split(' ').length")
                    self.assertEqual(columns, 3 if width >= 1024 else 2 if width >= 700 else 1)
                    self.assertTrue(page.locator(".gallery-library").evaluate("""el => {
                        const rect = s => el.querySelector(s).getBoundingClientRect();
                        const back = rect('.library-back'), title = rect('.library-card h1');
                        const card = rect('.library-card'), footer = rect('.library-card .client-hub__pagination');
                        const cover = rect('.client-hub__gallery-cover'), body = rect('.client-hub__gallery-body');
                        const search = rect('input[type=search]'), sort = rect('select');
                        return el.scrollWidth <= el.clientWidth + 1 && body.top >= cover.bottom - 1 &&
                            back.top >= card.top && title.right <= back.left && Math.abs(title.y + title.height / 2 - back.y - back.height / 2) <= 1 && title.top > card.top && footer.bottom < card.bottom &&
                            parseFloat(getComputedStyle(el.querySelector(".library-toolbar nav a")).fontSize) <= 14 &&
                            Math.abs(search.top - sort.top) <= 2 && search.right <= sort.left &&
                            Math.abs(rect('.client-hub__gallery-card').left - rect('.library-heading').left) <= 2;
                    }"""))
            self.assertEqual(page.locator(".client-hub__pagination [aria-disabled]").count(), 2)
            page.get_by_role("link", name="Archived 0").click()
            self.assertTrue(page.get_by_text("No matching galleries.", exact=False).is_visible())
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.get_by_role("link", name="Active 1").click()
            page.get_by_role("searchbox").fill("Shared")
            with page.expect_navigation():
                page.get_by_role("combobox", name="Sort galleries").select_option("name")
            self.assertIn("scope=active", page.url)
            self.assertIn("sort=name", page.url)
            self.assertIn("q=Shared", page.url)
            self.assertTrue(page.locator(".gallery-title-row").is_visible())
            browser.close()
        self.assertEqual(self.errors, [])

    def test_client_card_library_pagination(self):
        from playwright.sync_api import sync_playwright
        from .models import GalleryInvitation

        for index in range(12):
            gallery = Gallery.objects.create(photographer=self.gallery.photographer,
                name=f"Shared {index:02d}", slug=f"shared-{index}", status=Gallery.Status.PUBLISHED)
            GalleryInvitation.objects.create(gallery=gallery, email=self.owner.email, client_name="owner")
        url = reverse("clients:gallery-library") + "?scope=active&q=Shared&sort=name"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = self.visit(browser, self.owner, url)
            cards = page.locator(".client-hub__gallery-card")
            self.assertEqual(cards.count(), 12)
            first = cards.first.bounding_box()
            self.assertGreater(cards.nth(1).bounding_box()["x"], first["x"])
            with page.expect_navigation():
                page.get_by_role("link", name="Next", exact=True).click()
            for param in ("scope=active", "q=Shared", "sort=name", "page=2"):
                self.assertIn(param, page.url)
            self.assertEqual(cards.count(), 1)
            last = cards.first.bounding_box()
            for key in ("x", "width"):
                self.assertAlmostEqual(first[key], last[key], delta=1)
            self.assertEqual(page.locator(".client-hub__pagination [aria-current]").inner_text(), "Page 2 of 2")
            with page.expect_navigation():
                page.get_by_role("link", name="Previous", exact=True).click()
            self.assertEqual(cards.count(), 12)
            browser.close()
        self.assertEqual(self.errors, [])

    @override_settings(VISUAL_SEARCH_SELFIE_API_ENABLED=False)
    def test_client_dashboard_activity_and_inline_search(self):
        from playwright.sync_api import sync_playwright

        dashboard = reverse("clients:dashboard")
        self.client.force_login(self.owner)
        result = self.client.post(dashboard, {"event_code": str(self.gallery.public_id)})
        self.assertRedirects(result, reverse("galleries:client_account_gallery_access",
                                             args=[self.invite.pk]), fetch_redirect_response=False)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = self.visit(browser, self.owner, dashboard)
            for width in (390, 1280):
                page.set_viewport_size({"width": width, "height": 850})
                self.assertEqual(page.locator(".home-stats a").count(), 4)
                page.locator('[aria-controls="selfie-search"]').click()
                self.assertTrue(page.locator(".home-discovery #selfie-search").is_visible())
                self.assertEqual(page.locator("#selfie-search input").count(), 0)
                page.locator('[aria-controls="event-search"]').click()
                self.assertFalse(page.locator("#selfie-search").is_visible())
                self.assertTrue(page.locator(".home-discovery #event-search").is_visible())
                self.assertEqual(page.locator('[aria-controls="event-search"]').get_attribute("aria-expanded"), "true")
                field = page.locator("#event-code").bounding_box()
                submit = page.locator("#event-search button").bounding_box()
                if width < 800:
                    self.assertGreaterEqual(submit["y"], field["y"] + field["height"])
                    self.assertAlmostEqual(field["width"], submit["width"], delta=1)
                else:
                    self.assertAlmostEqual(field["y"], submit["y"], delta=1)
                    self.assertGreater(submit["x"], field["x"] + field["width"])
                page.locator("#event-code").fill("unmatched-code")
                page.locator("#event-search button").click()
                page.locator("#event-search [role=alert]").wait_for()
                page.locator('[aria-controls="event-search"]').click()
                self.assertFalse(page.locator("#event-search").is_visible())
            for action in ("saved", "downloads"):
                page.locator('.home-stats a[href*="activity=' + action + '"]').click()
                page.wait_for_url("**?activity=" + action + "#activity")
                self.assertTrue(page.locator("#activity").is_visible())
            browser.close()
        self.assertEqual(self.errors, [])

    def test_invitation_ownership_review(self):
        from playwright.sync_api import sync_playwright

        self.gallery.photographer.onboarding_completed = True
        self.gallery.photographer.save(update_fields=["onboarding_completed"])
        workspace = reverse("photographer_workspace:gallery_workspace", args=[self.gallery.pk]) + "?tab=client-access"
        self.client.force_login(self.owner)
        self.client.post(reverse("galleries:request_ownership_relinquishment", args=[self.invite.pk]),
                         {"confirm": "yes"})
        record = self.gallery.ownership_relinquishments.get()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = self.visit(browser, self.studio, workspace)
            light = page.locator(".lp-review-light.is-attention")
            self.assertEqual(light.count(), 1)
            self.assertEqual(light.evaluate("el => getComputedStyle(el,'::before').animationName"), "none")
            page.emulate_media(reduced_motion="no-preference")
            self.assertEqual(light.evaluate("el => getComputedStyle(el,'::before').animationName"), "lp-review-flash")
            for width in (390, 1280):
                page.set_viewport_size({"width": width, "height": 900})
                light.click()
                self.assertTrue(page.locator(".lp-review-decisions button[value=approve]").is_disabled())
                self.assertTrue(page.locator(".lp-access-table").evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
                self.assertTrue(page.locator(".lp-invite-actions-toggle").evaluate_all("""buttons =>
                    buttons.length >= 2 && buttons.every(b =>
                        Math.abs(b.getBoundingClientRect().left - buttons[0].getBoundingClientRect().left) <= 1)
                """))
                for label in page.locator(".lp-review-decisions label").all():
                    self.assertTrue(label.evaluate("""el => {
                        const box = el.querySelector('input').getBoundingClientRect();
                        const text = el.querySelector('span');
                        const center = text.getBoundingClientRect().top + parseFloat(getComputedStyle(text).lineHeight)/2;
                        return Math.abs(box.top + box.height/2 - center) <= 1;
                    }"""))
                light.click()
            page.goto(self.live_server_url + workspace + f"&review={record.pk}#ownership-request-{record.pk}")
            self.assertTrue(page.locator(".lp-review-decisions").is_visible())
            self.ownership_action(page, "Reject request")
            self.assertIn("tab=client-access", page.url)
            self.assertEqual(page.locator(".lp-review-light.is-attention").count(), 0)
            browser.close()
        record.refresh_from_db()
        self.assertEqual(record.status, "rejected")
        self.assertTrue(self.gallery.client_owners.filter(user=self.owner).exists())

    def test_invitation_transfer_consent_and_execution(self):
        self.gallery.photographer.onboarding_completed = True
        self.gallery.photographer.save(update_fields=["onboarding_completed"])
        workspace = reverse("photographer_workspace:gallery_workspace", args=[self.gallery.pk]) + "?tab=client-access"
        self.client.post(reverse("galleries:propose_ownership_transfer", args=[self.invite.pk]),
                         {"confirm": "yes", "replacement_email": self.other.email})
        record = self.gallery.ownership_relinquishments.get()
        review = reverse("galleries:review_ownership_relinquishment", args=[self.gallery.pk, record.pk])
        data = {"source": "invitations", "transfer_id": str(record.transfer.pk), "confirm": "yes", "action": "approve"}
        self.client.force_login(self.studio)
        self.assertContains(self.client.get(workspace), "lp-review-light is-waiting")
        self.assertEqual(self.client.post(review, data).status_code, 404)
        self.client.force_login(self.other)
        self.client.post(reverse("galleries:respond_ownership_transfer", args=[self.second.pk, record.transfer.pk]),
                         {"confirm": "yes", "action": "accept"})
        self.client.force_login(self.studio)
        with self.settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=False):
            self.assertNotContains(self.client.get(workspace), "lp-review-decisions")
            self.assertEqual(self.client.post(review, data).status_code, 404)
        self.assertContains(self.client.get(workspace), "lp-review-light is-attention")
        self.assertEqual(self.client.post(review, dict(data, transfer_id="")).status_code, 404)
        result = self.client.post(review, data)
        self.assertEqual(result.url, workspace + f"&review={record.pk}#ownership-request-{record.pk}")
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [self.other.pk])
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 1)

    def test_invitation_activity_after_account_gallery_open(self):
        self.gallery.photographer.onboarding_completed = True
        self.gallery.photographer.save(update_fields=["onboarding_completed"])
        url = reverse("galleries:invitation_activity", args=[self.gallery.pk])
        params = {"id": [self.invite.pk, self.second.pk]}
        studio = Client()
        studio.force_login(self.studio)
        self.assertEqual(self.client.get(url, params).status_code, 404)
        opened = self.client.get(reverse("galleries:client_account_gallery_access",
                                         args=[self.invite.pk]), follow=True)
        self.assertEqual(opened.status_code, 200)
        response = studio.get(url, params)
        self.assertIn("no-store", response["Cache-Control"])
        rows = {row["id"]: row for row in response.json()["rows"]}
        self.assertEqual(rows[str(self.invite.pk)]["label"], "Accepted")
        self.assertNotEqual(rows[str(self.invite.pk)]["access"], "Never")
        self.assertEqual(rows[str(self.second.pk)]["label"], "Sent")
        self.assertEqual(rows[str(self.second.pk)]["access"], "Never")

    def test_inline_gallery_removal_retention_and_decline(self):
        from playwright.sync_api import sync_playwright
        from apps.notifications.models import Notification

        self.gallery.photographer.onboarding_completed = True
        self.gallery.photographer.save(update_fields=["onboarding_completed"])
        workspace = reverse("photographer_workspace:gallery_workspace", args=[self.gallery.pk]) + "?tab=client-access"
        proposal = self.submit()
        studio = Client()
        studio.force_login(self.studio)
        response = studio.get(workspace)
        self.assertContains(response, "lp-review-light is-waiting")
        self.assertNotContains(response, 'class="lp-tab-attention"')
        self.assertNotContains(response, 'name="gallery_name"')
        self.assertNotContains(response, 'value="decline"')
        with self.settings(GALLERY_DELETION_REQUESTS_ENABLED=False):
            self.assertNotContains(studio.get(workspace), 'id="gallery-deletion"')
        self.client.post(reverse("galleries:decide_gallery_deletion", args=[self.invite.pk, proposal.pk]),
                         {"decision": "approve", "confirm": "yes", "ownership_revision": "0"})
        url = workspace + f"&removal={proposal.pk}#gallery-deletion"
        self.assertTrue(Notification.objects.filter(recipient=self.studio, action_url=url).exists())
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = self.visit(browser, self.studio, url)
            self.assertTrue(page.locator(".lp-tab-attention").is_visible())
            self.assertTrue(page.locator(".lp-review-light.is-attention").is_visible())
            panel = page.locator(f"#invite-actions-{self.invite.pk} #gallery-deletion")
            self.assertTrue(panel.is_visible())
            self.assertEqual(page.locator(f"#invite-actions-{self.second.pk} #gallery-deletion").count(), 0)
            self.assertEqual(panel.locator('[name="gallery_name"]').count(), 0)
            for width in (320, 390, 768, 1280):
                page.set_viewport_size({"width": width, "height": 900})
                self.assertTrue(panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
                self.assertTrue(panel.locator(".review-disabled").is_disabled())
                self.assertTrue(panel.locator(".review-lock").is_visible())
                retention = panel.locator("details").filter(has_text="Set retention date")
                retention.locator("summary").click()
                self.assertTrue(retention.locator("input[type=date]").is_visible())
                self.assertTrue(retention.locator(".retention-help").is_visible())
                self.assertTrue(retention.locator("input[type=date][required][min]").is_visible())
                self.assertTrue(retention.locator("input[type=checkbox][required]").is_visible())
                self.assertTrue(retention.evaluate("""el => {
                    const [date, confirm, save] = ["input[type=date]", ".gd-check", "button"]
                        .map(selector => el.querySelector(selector).getBoundingClientRect());
                    return el.scrollWidth <= el.clientWidth + 1 && (date.bottom <= confirm.top
                        ? confirm.bottom <= save.top
                        : Math.abs(date.bottom - save.bottom) <= 1 && date.right <= confirm.left
                            && confirm.right <= save.left);
                }"""))
                self.assertTrue(panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
                retention.locator("summary").click()
            decline = panel.locator("details").filter(has_text="Decline request")
            decline.locator("summary").click()
            decline.get_by_role("checkbox").check()
            with page.expect_navigation():
                decline.get_by_role("button").click()
            self.assertIn("tab=client-access", page.url)
            self.assertEqual(page.locator(".lp-review-count").count(), 0)
            browser.close()
        self.assertEqual(self.errors, [])
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, "declined")

"""Local-only responsive and drawer acceptance for all resource Data Evidence cards."""
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from .iw3_fixtures import assert_test_database
from .resource_contracts import contract_rows


class AIDataEvidenceBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def test_cards_drawers_and_responsive_layout(self):
        admin = get_user_model().objects.create_superuser(
            email="ae-browser@example.invalid", password="test")
        client = Client()
        client.force_login(admin)
        cookie = {"name": settings.SESSION_COOKIE_NAME,
                  "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                  "url": self.live_server_url}
        origin = urlsplit(self.live_server_url)

        def local_only(route):
            target = urlsplit(route.request.url)
            if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                route.continue_()
            else:
                route.abort()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context(reduced_motion="reduce")
                context.add_cookies([cookie])
                context.route("**/*", local_only)
                page = context.new_page()
                for route, domain in (("ai_operations", "ai"), ("storage_operations", "storage"),
                                      ("infrastructure_economics", "cost")):
                    expected = contract_rows(admin, domain)
                    url = self.live_server_url + reverse("internal_ops:" + route) + "?section=evidence"
                    for width in (1440, 1024, 768, 390):
                        with self.subTest(width=width):
                            page.set_viewport_size({"width": width, "height": 900})
                            self.assertEqual(page.goto(url, wait_until="load").status, 200)
                            page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                            cards = page.locator(".ae-card")
                            expect(cards).to_have_count(len(expected))
                            for heading in page.locator(".ae-heading h2, .ae-group-title, .ae-card > h4").all():
                                expect(heading).to_have_css("color", "rgb(25, 24, 23)")
                            groups = page.locator(".ae-workspace > .ae-group")
                            self.assertEqual(groups.count(), 2 if domain == "storage" else 3)
                            for group in groups.all():
                                expect(group).to_have_css("background-color", "rgb(255, 255, 255)")
                                expect(group).to_have_css("border-top-style", "solid")
                                self.assertGreaterEqual(float(group.evaluate("el => parseFloat(getComputedStyle(el).paddingTop)")), 12)
                                expect(group.locator(":scope > .ae-group-header")).to_be_visible()
                                nested = group.locator(":scope > .ae-grid > .ae-card")
                                self.assertGreaterEqual(nested.count(), 2)
                                bounds = group.bounding_box()
                                for card in nested.all():
                                    expect(card).to_have_css("background-color", "rgb(247, 246, 244)")
                                    box = card.bounding_box()
                                    self.assertGreater(box["x"], bounds["x"])
                                    self.assertLess(box["x"] + box["width"], bounds["x"] + bounds["width"])
                            first_group, second_group = groups.nth(0).bounding_box(), groups.nth(1).bounding_box()
                            self.assertAlmostEqual(second_group["y"] - first_group["y"] - first_group["height"], 16, delta=2)
                            for grid in page.locator(".ae-grid").all():
                                columns = grid.evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length")
                                self.assertLessEqual(columns, 3)
                                if width == 390:
                                    self.assertEqual(columns, 1)
                            first, second = cards.nth(0).bounding_box(), cards.nth(1).bounding_box()
                            if width == 1440:
                                self.assertAlmostEqual(first["y"], second["y"], delta=2)
                                self.assertGreater(second["x"], first["x"])
                            if width == 390:
                                self.assertAlmostEqual(first["x"], second["x"], delta=2)
                                self.assertGreater(second["y"], first["y"])
                            opener = cards.first.get_by_role("button", name="Open evidence")
                            expect(opener).to_be_visible()
                            for fallback in page.locator(".ae-fallback").all():
                                expect(fallback).to_be_hidden()
                            opener.click()
                            drawer = page.get_by_role("dialog")
                            expect(drawer).to_be_visible()
                            expect(drawer.locator("header h2")).to_have_text(expected[0]["label"])
                            expect(drawer.locator("header h2")).to_have_css("color", "rgb(25, 24, 23)")
                            expect(drawer).to_contain_text(expected[0]["source"])
                            expect(drawer.locator("header")).to_be_in_viewport()
                            expect(drawer.locator("footer")).to_be_in_viewport()
                            page.keyboard.press("Escape")
                            expect(drawer).not_to_be_visible()
                            expect(opener).to_be_focused()
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                context.close()
                fallback = browser.new_context(java_script_enabled=False)
                fallback.add_cookies([cookie])
                fallback.route("**/*", local_only)
                page = fallback.new_page()
                for route, domain in (("ai_operations", "ai"), ("storage_operations", "storage"),
                                      ("infrastructure_economics", "cost")):
                    expected = contract_rows(admin, domain)
                    url = self.live_server_url + reverse("internal_ops:" + route) + "?section=evidence"
                    self.assertEqual(page.goto(url, wait_until="load").status, 200)
                    details = page.locator(".ae-fallback").first
                    expect(details).to_be_visible()
                    details.locator("summary").click()
                    expect(details).to_contain_text(expected[0]["source"])
                    expect(details.locator("dd").first).to_be_visible()
                fallback.close()
            finally:
                browser.close()

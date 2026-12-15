"""Focused local-only IW10 foundation Chromium acceptance."""
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from .iw3_fixtures import assert_test_database


class ResourceWorkspaceBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def setUp(self):
        admin = get_user_model().objects.create_superuser(
            email="iw10-browser@example.invalid", password="Browser-test-123")
        client = Client()
        client.force_login(admin)
        self.cookie = {"name": settings.SESSION_COOKIE_NAME,
                       "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                       "url": self.live_server_url}

    def test_bookmarks_drawer_and_responsive_layout(self):
        origin = urlsplit(self.live_server_url)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                context.add_cookies([self.cookie])

                def local_only(route):
                    target = urlsplit(route.request.url)
                    if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                        route.continue_()
                    else:
                        route.abort()

                context.route("**/*", local_only)
                page = context.new_page()
                for width in (1440, 768, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    for route in ("ai_operations", "storage_operations", "infrastructure_economics"):
                        with self.subTest(width=width, route=route):
                            url = self.live_server_url + reverse("internal_ops:" + route)
                            self.assertEqual(page.goto(url, wait_until="load").status, 200)
                            page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                            expect(page.locator("#internalMainContent h1")).to_be_visible()
                            nav = page.get_by_role("navigation", name="Resource operations sections")
                            expect(nav.get_by_role("link", name="Overview")).to_have_attribute("aria-current", "page")
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                            nav.get_by_role("link", name="Data evidence").click()
                            expect(nav.get_by_role("link", name="Data evidence")).to_have_attribute("aria-current", "page")
                            self.assertIn("section=evidence", page.url)
                            opener = page.get_by_role("button", name="Open evidence").first
                            expect(opener).to_be_visible()
                            opener.click()
                            drawer = page.get_by_role("dialog")
                            expect(drawer).to_be_visible()
                            expect(drawer.locator("header")).to_be_in_viewport()
                            expect(drawer.locator("footer")).to_be_in_viewport()
                            page.keyboard.press("Escape")
                            expect(drawer).not_to_be_visible()
                            expect(opener).to_be_focused()
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                context.close()
            finally:
                browser.close()

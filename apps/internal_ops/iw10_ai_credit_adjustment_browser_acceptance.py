"""Focused local-only responsive credit adjustment UI acceptance."""
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright
from apps.accounts.models import PhotographerProfile
from .iw3_fixtures import assert_test_database


class AICreditAdjustmentBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def test_layout_and_filters(self):
        from .iw10_browser_fixtures import seed_free_browser_plan
        seed_free_browser_plan()
        User = get_user_model()
        admin = User.objects.create_superuser(email="ca-browser@example.invalid", password="test")
        owner = User.objects.create_user(email="ca-browser-owner@example.invalid", password="test",
                                         primary_role=User.PrimaryRole.PHOTOGRAPHER)
        studio = PhotographerProfile.objects.create(user=owner, slug="ca-browser")
        client = Client()
        client.force_login(admin)
        cookie = {"name": settings.SESSION_COOKIE_NAME, "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                  "url": self.live_server_url}
        url = self.live_server_url + reverse("internal_ops:ai_operations") + "?section=approvals"
        origin = urlsplit(self.live_server_url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context(reduced_motion="reduce")
                context.add_cookies([cookie])
                def local_only(route):
                    target = urlsplit(route.request.url)
                    if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*", local_only)
                page = context.new_page()
                for width in (1440, 1024, 768, 390):
                    with self.subTest(width=width):
                        page.set_viewport_size({"width": width, "height": 900})
                        self.assertEqual(page.goto(url, wait_until="load").status, 200)
                        page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                        for heading in page.locator(".ca-workspace h2, .ca-workspace h3").all():
                            expect(heading).to_have_css("color", "rgb(25, 24, 23)")
                        search = page.locator("#ca-workspace-search")
                        button = page.get_by_role("button", name="Search", exact=True)
                        self.assertAlmostEqual(search.bounding_box()["height"], button.bounding_box()["height"], delta=1)
                        if width >= 1024:
                            self.assertAlmostEqual(search.bounding_box()["y"], button.bounding_box()["y"], delta=1)
                        search.fill(str(studio.pk))
                        button.click()
                        expect(page.locator("#ca-photographer")).to_have_value(str(studio.pk))
                        expect(page.get_by_role("button", name="Create approval request")).to_be_visible()
                        expect(page.get_by_text("No matching AI-credit requests.")).to_be_visible()
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                        search.fill("no-such-workspace")
                        button.click()
                        expect(page.get_by_text("No matching workspaces")).to_be_visible()
                        expect(page.get_by_role("button", name="Create approval request")).to_have_count(0)
                context.close()
            finally:
                browser.close()

"""Local-only responsive AI History acceptance."""
from datetime import timedelta
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from .iw3_fixtures import assert_test_database
from .intelligence_snapshots import _current_day, sync_registry
from .models import MetricAggregationRun, MetricSnapshot


class AIHistoryBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def test_history_windows_and_layout(self):
        admin = get_user_model().objects.create_superuser(
            email="ai-history-browser@example.invalid", password="test")
        client = Client()
        client.force_login(admin)
        cookie = {"name": settings.SESSION_COOKIE_NAME,
                  "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                  "url": self.live_server_url}
        url = self.live_server_url + reverse("internal_ops:ai_operations") + "?section=history"
        origin = urlsplit(self.live_server_url)
        today = _current_day(timezone.now()).start
        day = today - timedelta(days=1)
        definition = sync_registry()["resource.attempt_starts"]
        run = MetricAggregationRun.objects.create(requested_start=day, requested_end=today, status="succeeded")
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
                    page.set_viewport_size({"width": width, "height": 900})
                    self.assertEqual(page.goto(url, wait_until="load").status, 200)
                    page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                    expect(page.get_by_text("No measured days in this window")).to_be_visible()
                    select = page.locator("#history-days")
                    select.select_option("7")
                    button = page.get_by_role("button", name="Apply", exact=True)
                    self.assertAlmostEqual(select.bounding_box()["height"], button.bounding_box()["height"], delta=1)
                    button.click()
                    expect(select).to_have_value("7")
                    self.assertIn("days=7", page.url)
                    page.locator(".ah-records summary").first.click()
                    expect(page.locator(".ah-records table").first).to_be_visible()
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                MetricSnapshot.objects.create(definition=definition, run=run, period_start=day,
                    period_end=today, calculated_at=today, status="measured", value=0)
                for width in (1440, 1024, 768, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    self.assertEqual(page.goto(url + "&days=90", wait_until="load").status, 200)
                    page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                    expect(page.locator(".ah-mark.ah-zero")).to_have_count(1)
                    expect(page.locator(".ah-mark.ah-missing")).to_have_count(89)
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                context.close()
            finally:
                browser.close()

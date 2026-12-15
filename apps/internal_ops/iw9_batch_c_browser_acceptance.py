"""Single browser smoke for snapshot-only financial intelligence views."""
from datetime import timedelta
from unittest import skipUnless
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from .intelligence_snapshots import sync_registry, _current_day
from .models import MetricAggregationRun, MetricSnapshot
from .iw3_fixtures import assert_test_database

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@skipUnless(sync_playwright is not None, "Install Playwright and Chromium for IW9 browser acceptance")
class FinancialIntelligenceBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def setUp(self):
        admin = get_user_model().objects.create_superuser(email="iw9c-browser@example.invalid", password="Browser-test-123")
        defs = sync_registry()
        now = timezone.now()
        day = _current_day(now)
        run = MetricAggregationRun.objects.create(requested_start=day.start-timedelta(days=1),
            requested_end=day.start, status="partial", finished_at=now)
        for key, dim, value in (("subscription.active", "", 3), ("finance.outstanding", "EUR", 120),
                                 ("finance_reconciliation.failed_checks", "", 0)):
            MetricSnapshot.objects.create(definition=defs[key], run=run, dimension=dim, value=value,
                period_start=day.start, period_end=day.end, calculated_at=now, status="measured")
        self.platform = reverse("internal_ops:subscription_intelligence")
        self.photo = reverse("internal_ops:photographer_intelligence")
        client = Client()
        client.force_login(admin)
        self.cookie = {"name": settings.SESSION_COOKIE_NAME,
            "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": self.live_server_url}

    def test_financial_history_filters_and_domain_navigation(self):
        origin = urlsplit(self.live_server_url)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport={"width": 1366, "height": 900})
                context.add_cookies([self.cookie])
                def local_only(route):
                    target = urlsplit(route.request.url)
                    if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*", local_only)
                page = context.new_page()
                response = page.goto(self.live_server_url+self.platform, wait_until="load")
                self.assertEqual(response.status, 200)
                expect(page.get_by_role("heading", name="Subscription Intelligence & Provider Readiness", exact=True)).to_be_visible()
                expect(page.get_by_role("heading", name="Active plan distribution")).to_be_visible()
                page.get_by_role("link", name="Back to Financial Operations").click()
                page.get_by_role("link", name="Open historical photographer intelligence and reconciliation monitoring").click()
                expect(page.get_by_role("heading", name="Photographer Financial Intelligence", exact=True)).to_be_visible()
                page.get_by_label("History period", exact=True).select_option("7")
                page.get_by_label("Reporting currency", exact=True).select_option("EUR")
                page.get_by_role("button", name="Apply filters").click()
                expect(page.get_by_text("EUR 120.00", exact=True)).to_be_visible()
                expect(page.get_by_label("History period", exact=True)).to_have_value("7")
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.get_by_role("heading", name="Measured trends")).to_be_visible()
                expect(page.get_by_text("No measured daily trend points", exact=True)).to_be_visible()
                page.get_by_text("View daily evidence · 7 days", exact=True).click()
                expect(page.get_by_role("region", name="Daily observation history")).to_be_visible()
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 2)
                expect(page.get_by_role("link", name="Live financial exceptions")).to_be_visible()
                context.close()
            finally:
                browser.close()

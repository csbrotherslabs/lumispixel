"""Single local browser smoke path for the new IW9 financial surfaces."""
from unittest import skipUnless
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Plan
from apps.clients.models import Client as CRMClient, ClientInvoice
from apps.dashboard.financial_actions import add_credit
from .iw3_fixtures import assert_test_database

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@skipUnless(sync_playwright is not None, "Install Playwright and Chromium for IW9 browser acceptance")
class FinancialIntegrityBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def setUp(self):
        Plan.objects.update_or_create(code="free", defaults={"name": "Free", "is_active": True, "customer_selectable": True})
        User = get_user_model()
        admin = User.objects.create_superuser(email="iw9b-browser-admin@example.invalid", password="Browser-test-123")
        owner = User.objects.create_user(email="iw9b-browser-owner@example.invalid", password="Browser-test-123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        profile = PhotographerProfile.objects.create(user=owner, slug="iw9b-browser", onboarding_completed=True)
        customer = CRMClient.objects.create(photographer=profile, first_name="Browser client")
        invoice = ClientInvoice.objects.create(photographer=profile, client=customer, total=100, currency="EUR", status="sent")
        credit, _ = add_credit(profile, {"client": customer.pk, "invoice": invoice.pk, "amount": "40", "reason": "Browser credit"})
        self.report = reverse("internal_ops:photographer_financial_operations")
        self.credit = reverse("photographer_workspace:financial_record_detail", args=["credit", credit.pk])
        self.cookies = []
        for user in (admin, owner):
            client = Client()
            client.force_login(user)
            self.cookies.append({"name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": self.live_server_url})

    def test_internal_report_and_credit_application(self):
        origin = urlsplit(self.live_server_url)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport={"width": 1366, "height": 900})
                def local_only(route):
                    target = urlsplit(route.request.url)
                    if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*", local_only)
                context.add_cookies([self.cookies[0]])
                page = context.new_page()
                response = page.goto(self.live_server_url + self.report, wait_until="load")
                self.assertEqual(response.status, 200)
                expect(page.get_by_role("heading", name="Photographer Financial Operations", exact=True)).to_be_visible()
                expect(page.get_by_role("heading", name="Financial amounts by currency")).to_be_visible()
                expect(page.get_by_role("heading", name="Recorded cash & receivables")).to_be_visible()
                page.get_by_text("View complete currency evidence", exact=True).click()
                expect(page.get_by_role("region", name="Financial amounts by currency")).to_be_visible()
                page.get_by_label("Activity period", exact=True).select_option("7")
                page.get_by_role("button", name="Apply period").click()
                expect(page.get_by_label("Activity period", exact=True)).to_have_value("7")
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.get_by_role("heading", name="Financial integrity exceptions")).to_be_visible()
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - window.innerWidth"), 2)
                context.clear_cookies()
                context.add_cookies([self.cookies[1]])
                response = page.goto(self.live_server_url + self.credit, wait_until="load")
                self.assertEqual(response.status, 200)
                expect(page.get_by_role("heading", name="Credit applications")).to_be_visible()
                page.get_by_label("Amount to apply (EUR)", exact=True).fill("10")
                page.get_by_role("checkbox", name="Confirm this non-cash application to the linked invoice.").check()
                page.get_by_role("button", name="Apply credit", exact=True).click()
                expect(page.get_by_text("Available to apply: EUR 30.00", exact=True)).to_be_visible()
                context.close()
            finally:
                browser.close()

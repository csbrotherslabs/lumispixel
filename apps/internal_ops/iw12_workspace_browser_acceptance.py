"""One consolidated Chromium pass over Automation and Email pages; synthetic test database only."""
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright
from .iw3_fixtures import assert_test_database



class AutomationWorkspaceBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def test_responsive_workspace_and_keyboard(self):
        user=get_user_model().objects.create_superuser(email="iw12-browser@example.invalid",password="test")
        client=Client()
        client.force_login(user)
        from apps.notifications.models import EmailDelivery
        row = EmailDelivery.objects.create(idempotency_key="x"*64, event_key="browser", status="uncertain",
            subject="PRIVATE-TEST", plain_body="PRIVATE-TEST", recipients=["private@example.invalid"])
        root = reverse("internal_ops:automation_center")
        email = reverse("internal_ops:email_operations")
        routes = [root] + [root+"?section="+s for s in ("jobs","workflows","findings","support","finance","trends")]
        routes += [email, email+"?section=trends", email+"?section=evidence",
                   reverse("internal_ops:email_delivery_detail", args=[row.pk]), reverse("internal_ops:email_exceptions")]
        origin=urlsplit(self.live_server_url)
        def local_only(route):
            target=urlsplit(route.request.url)
            if (target.scheme,target.netloc)==(origin.scheme,origin.netloc):
                route.continue_()
            else:
                route.abort()
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            try:
                context=browser.new_context(reduced_motion="reduce")
                context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,
                    "value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":self.live_server_url}])
                context.route("**/*",local_only)
                page=context.new_page()
                for width in (1440,1024,768,390):
                    page.set_viewport_size({"width":width,"height":900})
                    for path in routes:
                        with self.subTest(width=width,path=path):
                            self.assertEqual(page.goto(self.live_server_url+path).status, 200)
                            expect(page.locator("#internalMainContent h1")).to_have_count(1)
                            expect(page.locator(".ao nav.sh-nav [aria-current=page]")).to_have_count(1)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                            self.assertNotIn("PRIVATE-TEST", page.locator(".ao").inner_text())
                    page.goto(self.live_server_url+root)
                    expect(page.locator(".ao nav [aria-current=page]")).to_have_text("Overview")
                    expect(page.locator("#ao-health")).to_be_visible()
                    overview_summary = page.locator(".ao-trend-detail summary")
                    overview_summary.focus()
                    page.keyboard.press("Enter")
                    expect(page.get_by_role("region", name="Daily execution counts")).to_be_visible()
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                    page.goto(self.live_server_url+reverse("internal_ops:email_exceptions"))
                    summary = page.locator(".ao summary").first
                    summary.focus()
                    page.keyboard.press("Enter")
                    expect(page.get_by_label("Provider evidence reference")).to_be_visible()
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
            finally:
                browser.close()

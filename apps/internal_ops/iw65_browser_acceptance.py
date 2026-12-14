"""Local browser checks for command overview and live cohort."""
from urllib.parse import urlsplit
from unittest import skipUnless
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from apps.accounts.models import User,ClientProfile
from .customer_command import refresh_customer_command
try:
    from playwright.sync_api import sync_playwright,expect
except ImportError:
    sync_playwright=None


@skipUnless(sync_playwright is not None,"Install Playwright and Chromium")
class CustomerCommandBrowserTests(StaticLiveServerTestCase):
    def test_responsive_keyboard_and_period_navigation(self):
        admin=User.objects.create_superuser(email="iw65-browser@example.invalid",password="test")
        customer=User.objects.create_user(email="iw65-browser-customer@example.invalid",password="test",
            first_name="Long"*30)
        ClientProfile.objects.create(user=customer)
        refresh_customer_command()
        client=Client()
        client.force_login(admin)
        cookie={"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url":self.live_server_url}
        origin=urlsplit(self.live_server_url)
        def local_only(route):
            target=urlsplit(route.request.url)
            if (target.scheme,target.netloc)==(origin.scheme,origin.netloc):
                route.continue_()
            else:
                route.abort()
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                for width in (1440,768,390,320):
                    context=browser.new_context(viewport={"width":width,"height":900})
                    context.add_cookies([cookie])
                    context.route("**/*",local_only)
                    page=context.new_page()
                    response=page.goto(self.live_server_url+reverse("internal_ops:customer_command"),wait_until="load")
                    self.assertEqual(response.status,200)
                    expect(page.locator("main h1")).to_have_text("Customer Command Center")
                    page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                    expect(page.locator(".iw65-kpis > article")).to_have_count(4)
                    expect(page.locator('#internalSidebar a[aria-label="Customers"]')).to_have_count(1)
                    expect(page.locator('#internalSidebar a[aria-label="Customer Overview"]')).to_have_count(0)
                    expect(page.locator('.iw65-tabs a[aria-current]')).to_contain_text("Overview")
                    expect(page.locator('.iw65-donut')).to_be_visible()
                    expect(page.locator('.iw65-status-row')).to_have_count(7)
                    expect(page.locator('.iw65-reconciliation')).not_to_have_attribute("open","")
                    page.locator('.iw65-reconciliation > summary').focus()
                    page.keyboard.press("Enter")
                    expect(page.locator('.iw65-definitions')).to_be_visible()
                    page.keyboard.press("Enter")
                    page.locator(".iw65-period a").filter(has_text="90 days").click()
                    expect(page.locator(".iw65-period a[aria-current]")).to_have_text("90 days")
                    summary=page.locator(".iw65-data summary")
                    summary.focus()
                    page.keyboard.press("Enter")
                    expect(page.locator(".iw65-data tbody tr")).to_have_count(90)
                    link=page.locator(".iw65-kpis article").first.locator("a")
                    link.focus()
                    page.keyboard.press("Enter")
                    expect(page.locator("main h1")).to_have_text("Operational customers")
                    page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"),
                        f"Cohort overflow at {width}px: " + str(page.evaluate("({scroll:document.documentElement.scrollWidth, viewport:document.documentElement.clientWidth})")))
                    expect(page.locator(".iw65-tabs a[aria-current]")).to_contain_text("All Customers")
                    context.close()
            finally:
                browser.close()

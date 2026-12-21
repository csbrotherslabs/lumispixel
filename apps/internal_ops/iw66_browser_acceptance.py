"""Local responsive directory and keyboard navigation acceptance."""
from urllib.parse import urlsplit
from unittest import skipUnless
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from apps.accounts.models import User, ClientProfile
from .customer_command import refresh_customer_command
try:
    from playwright.sync_api import sync_playwright, expect
except ImportError:
    sync_playwright=None


@skipUnless(sync_playwright is not None,"Install Playwright and Chromium")
class DirectoryBrowserTests(StaticLiveServerTestCase):
    def test_directory_responsive_filters_and_navigation(self):
        admin=User.objects.create_superuser(email="iw66-browser@example.invalid",password="test")
        users=User.objects.bulk_create([User(email=f"iw66-browser-{i}@example.invalid",password="!",
            first_name="Long"*37,last_name="Customer") for i in range(55)])
        ClientProfile.objects.bulk_create([ClientProfile(user=u) for u in users])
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
                    response=page.goto(self.live_server_url+reverse("internal_ops:customer_cohort"),wait_until="load")
                    self.assertEqual(response.status,200)
                    page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                    expect(page.locator(".iw65-tabs a[aria-current]")).to_contain_text("All Customers")
                    expect(page.locator("tr[data-customer-id]")).to_have_count(50)
                    expect(page.locator(".iw66-summary-head h2")).to_have_css("color","rgb(25, 24, 23)")
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"), f"Directory overflow at {width}px")
                    table=page.get_by_role("region",name="Customer cohort table")
                    table.focus()
                    expect(table).to_be_focused()
                    page.get_by_role("link",name="Next page").focus()
                    page.keyboard.press("Enter")
                    expect(page.locator("tr[data-customer-id]")).to_have_count(5)
                    page.get_by_role("link",name="Previous page").click()
                    expect(page.locator("tr[data-customer-id]")).to_have_count(50)
                    search=page.get_by_role("searchbox")
                    search.fill(users[0].email)
                    search.press("Enter")
                    expect(page.locator("tr[data-customer-id]")).to_have_count(1)
                    expect(page.locator("tr[data-customer-id]")).to_contain_text(users[0].email)
                    page.get_by_role("link",name="Clear filters").click()
                    expect(page.locator("tr[data-customer-id]")).to_have_count(50)
                    page.get_by_role("searchbox").fill("no-result-zzzz")
                    page.get_by_role("button",name="Apply filters").click()
                    expect(page.get_by_text("No matching current customers")).to_be_visible()
                    context.close()
            finally:
                browser.close()

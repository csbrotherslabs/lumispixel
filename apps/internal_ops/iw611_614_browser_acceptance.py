"""Four viewport, keyboard and cohort navigation acceptance."""
from urllib.parse import urlsplit
from unittest import skipUnless
from datetime import timedelta
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User,ClientProfile
from .customer_segments import refresh_customer_segments
try:
    from playwright.sync_api import sync_playwright,expect
except ImportError:
    sync_playwright=None

@skipUnless(sync_playwright is not None,"Install Playwright and Chromium")
class SegmentsBrowserTests(StaticLiveServerTestCase):
    def test_segment_and_notes_keyboard_navigation(self):
        admin=User.objects.create_superuser(email="iw611-browser@example.invalid",password="test")
        target=User.objects.create_user(email="iw611-browser-target@example.invalid",password="test",
            first_name="Long"*35,date_joined=timezone.now()-timedelta(days=10))
        ClientProfile.objects.create(user=target)
        refresh_customer_segments()
        client=Client();client.force_login(admin)
        cookie={"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":self.live_server_url}
        origin=urlsplit(self.live_server_url)
        def local_only(route):
            u=urlsplit(route.request.url)
            if (u.scheme,u.netloc)==(origin.scheme,origin.netloc): route.continue_()
            else: route.abort()
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                for width in (1440,768,390,320):
                    context=browser.new_context(viewport={"width":width,"height":900})
                    context.add_cookies([cookie]);context.route("**/*",local_only)
                    page=context.new_page()
                    page.goto(self.live_server_url+reverse("internal_ops:customer_segments"),wait_until="load")
                    def check():
                        page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                        expect(page.locator("main h1")).to_have_count(1)
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"),width)
                    check()
                    expect(page.locator(".iw611-card")).to_have_count(13)
                    link=page.get_by_role("link",name="View Onboarding incomplete · 7+ days",exact=True)
                    link.focus();page.keyboard.press("Enter")
                    expect(page.locator("main h1")).to_have_text("Onboarding incomplete · 7+ days")
                    check()
                    expect(page.locator("tr[data-customer-id]")).to_have_count(1)
                    page.get_by_role("link",name="Open account").click()
                    check()
                    link=page.get_by_role("link",name="Internal notes",exact=True)
                    link.focus();page.keyboard.press("Enter")
                    expect(page.locator("main h1")).to_have_text("Internal customer notes")
                    expect(page.get_by_text("No internal notes.")).to_be_visible()
                    check()
                    context.close()
            finally:
                browser.close()

"""One consolidated Chromium pass over System Health pages; synthetic test database only."""
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright
from .iw3_fixtures import assert_test_database
from .monitoring_contracts import registry


class SystemWorkspaceBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def test_workspace_responsive_navigation_and_drawer(self):
        user=get_user_model().objects.create_superuser(email="iw11-browser@example.invalid",password="test")
        client=Client()
        client.force_login(user)
        root=reverse("internal_ops:system")
        routes=[root,root+"?section=infrastructure",root+"?section=workers",
            reverse("internal_ops:system_incidents"),reverse("internal_ops:system_reliability"),
            root+"?section=evidence",reverse("internal_ops:system_maintenance")]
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
                for width in (1440,768,390):
                    page.set_viewport_size({"width":width,"height":900})
                    for path in routes:
                        with self.subTest(width=width,path=path):
                            self.assertEqual(page.goto(self.live_server_url+path,wait_until="load").status,200)
                            page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                            expect(page.locator(".sh-workspace .opx-hero h1")).to_have_text("System Health")
                            expect(page.locator(".sh-nav a")).to_have_count(6)
                            expect(page.locator(".sh-nav [aria-current=page]")).to_have_count(1)
                            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+2)
                            self.assertEqual(page.locator(".sh-workspace").evaluate("e => getComputedStyle(e).rowGap"),"16px")
                            for form in page.locator(".sh-filter").all():
                                heights=form.locator("input:not([type=hidden]), select, button").evaluate_all("els=>els.map(e=>e.getBoundingClientRect().height)")
                                if heights:
                                    self.assertLessEqual(max(heights)-min(heights),2)
                            if "section=evidence" in path:
                                cards=page.locator(".sh-evidence-card")
                                expect(cards).to_have_count(len(registry()))
                                groups=page.locator(".sh-evidence-group")
                                expect(groups).to_have_count(4)
                                opener=cards.first.get_by_role("button",name="Open evidence")
                                opener.click()
                                drawer=page.get_by_role("dialog")
                                expect(drawer).to_be_visible()
                                page.keyboard.press("Escape")
                                expect(drawer).to_have_count(0)
                                expect(opener).to_be_focused()
                                opener.click()
                                page.get_by_role("button",name="Close evidence").click()
                                expect(opener).to_be_focused()
                                if width==1440:
                                    opener.click()
                                    page.mouse.click(10,100)
                                    expect(opener).to_be_focused()
                context.close()
            finally:
                browser.close()

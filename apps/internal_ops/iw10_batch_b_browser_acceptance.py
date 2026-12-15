"""Extend the existing IW10 local Chromium harness to new processing sections."""
from urllib.parse import urlsplit
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright
from .iw10_batch_a_browser_acceptance import ResourceWorkspaceBrowserAcceptance


class ProcessingBrowserAcceptance(ResourceWorkspaceBrowserAcceptance):
    def test_bookmarks_drawer_and_responsive_layout(self):
        origin = urlsplit(self.live_server_url)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                context.add_cookies([self.cookie])
                def local_only(route):
                    target = urlsplit(route.request.url)
                    if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*", local_only)
                page = context.new_page()
                url = self.live_server_url + reverse("internal_ops:ai_operations")
                for width in (1440, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    self.assertEqual(page.goto(url, wait_until="load").status, 200)
                    nav = page.get_by_role("navigation", name="Resource operations sections")
                    for section in ("Processing jobs", "Attempts", "Workers & queues", "Exceptions"):
                        nav.get_by_role("link", name=section, exact=True).click()
                        expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                    page.get_by_label("Pipeline", exact=True).select_option("semantic")
                    page.get_by_role("button", name="Apply filters").click()
                    self.assertIn("pipeline=semantic", page.url)
                    expect(page.get_by_label("Pipeline", exact=True)).to_have_value("semantic")
                context.close()
            finally:
                browser.close()

"""Extend the existing IW10 local Chromium harness to new processing sections."""
from urllib.parse import urlsplit
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright
from .iw10_batch_a_browser_acceptance import ResourceWorkspaceBrowserAcceptance


class ProcessingBrowserAcceptance(ResourceWorkspaceBrowserAcceptance):
    def setUp(self):
        super().setUp()
        # Django ORM work must finish before Playwright starts its event loop.
        from apps.accounts.models import User, PhotographerProfile
        owner = User.objects.create_user(email="iw10-profile-browser@example.invalid",
            password="test-password", primary_role=User.PrimaryRole.PHOTOGRAPHER)
        self.workspace_id = PhotographerProfile.objects.create(user=owner, slug="iw10-profile-browser").pk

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
                def assert_layout(width, section):
                    # Match Batch A: inspect the completed sidebar initialization.
                    page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                    expect(page.locator("#internalMainContent h1")).to_be_visible()
                    result = page.evaluate("""() => {
                        const root = document.documentElement;
                        return {width: root.clientWidth, scroll: root.scrollWidth,
                            offenders: Array.from(document.querySelectorAll('#internalMainContent *'))
                                .filter(el => {
                                    const r = el.getBoundingClientRect();
                                    return r.width && r.right > root.clientWidth + 2 &&
                                        !el.closest('.lp-internal-table-region, .iw10-nav');
                                }).slice(0, 10).map(el => ({
                                    tag: el.tagName, className: String(el.className).slice(0, 120),
                                    right: Math.round(el.getBoundingClientRect().right)
                                }))};
                    }""")
                    self.assertLessEqual(result["scroll"], result["width"] + 2,
                                         f"viewport={width} section={section} url={page.url}: {result}")

                for width in (1440, 768, 390, 320):
                    page.set_viewport_size({"width": width, "height": 900})
                    self.assertEqual(page.goto(url, wait_until="load").status, 200)
                    nav = page.get_by_role("navigation", name="Resource operations sections")
                    with self.subTest(width=width, section="Overview"):
                        assert_layout(width, "Overview")
                    for section in ("Processing jobs", "Attempts", "Workers & queues", "Exceptions"):
                        with self.subTest(width=width, section=section):
                            nav.get_by_role("link", name=section, exact=True).click()
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, section)
                    page.get_by_label("Pipeline", exact=True).select_option("semantic")
                    page.get_by_role("button", name="Apply filters").click()
                    expect(page.get_by_label("Pipeline", exact=True)).to_have_value("semantic")
                    self.assertIn("pipeline=semantic", page.url)
                    with self.subTest(width=width, section="Filtered exceptions"):
                        assert_layout(width, "Filtered exceptions")
                    for section in ("AI credits & usage", "Ledger", "Reconciliation", "Credit adjustments"):
                        with self.subTest(width=width, section=section):
                            nav.get_by_role("link", name=section, exact=True).click()
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, section)
                    page.get_by_text("New credit grant request", exact=True).click()
                    expect(page.get_by_label("Purchased AI units")).to_be_visible()
                    assert_layout(width, "Grant form")
                    storage_url = self.live_server_url + reverse("internal_ops:storage_operations")
                    self.assertEqual(page.goto(storage_url, wait_until="load").status, 200)
                    for section in ("Overview", "Photographer storage", "Gallery storage", "Reconciliation", "Physical inventory", "Uploads", "Deletions"):
                        with self.subTest(width=width, storage_section=section):
                            nav.get_by_role("link", name=section, exact=True).click()
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, "Storage " + section)
                    page.get_by_label("State", exact=True).select_option("exhausted")
                    page.get_by_role("button", name="Apply filters").click()
                    expect(page.get_by_label("State", exact=True)).to_have_value("exhausted")
                    assert_layout(width, "Filtered deletions")
                    cost_url = self.live_server_url + reverse("internal_ops:infrastructure_economics")
                    self.assertEqual(page.goto(cost_url, wait_until="load").status, 200)
                    for section in ("Overview", "Provider costs", "Rate cards", "Allocations", "Unit economics"):
                        with self.subTest(width=width, cost_section=section):
                            nav.get_by_role("link", name=section, exact=True).click()
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, "Infrastructure " + section)
                    page.get_by_label("Evidence basis", exact=True).select_option("estimated")
                    page.get_by_role("button", name="Apply filters").click()
                    expect(page.get_by_label("Evidence basis", exact=True)).to_have_value("estimated")
                    assert_layout(width, "Filtered unit economics")
                    for route in ("ai_operations","storage_operations","infrastructure_economics"):
                        history_url = self.live_server_url + reverse("internal_ops:"+route) + "?section=history"
                        self.assertEqual(page.goto(history_url, wait_until="load").status, 200)
                        assert_layout(width, route+" history")
                    profile_url = self.live_server_url + reverse("internal_ops:photographer_detail", args=[self.workspace_id]) + "?section=resources"
                    self.assertEqual(page.goto(profile_url, wait_until="load").status, 200)
                    expect(page.get_by_role("heading",name="Storage and capacity")).to_be_visible()
                    assert_layout(width, "Photographer resource profile")
                context.close()
            finally:
                browser.close()

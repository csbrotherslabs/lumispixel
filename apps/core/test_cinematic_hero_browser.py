"""Opt-in Chromium acceptance tests for HP3."""
import os
import unittest

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse


@unittest.skipUnless(os.environ.get("LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E") == "1",
                     "Opt-in homepage Chromium acceptance tests")
class CinematicHeroBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        super().setUp()
        # Seed the public catalog in the synchronous Django test context.
        # Playwright's sync API runs an event loop on this thread, so ORM
        # fixture creation must finish before starting Playwright.
        self._seed_browser_pricing_catalog()

        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        self.addCleanup(self.playwright.stop)
        self.browser = self.playwright.chromium.launch(headless=True)
        self.addCleanup(self.browser.close)

    def _assert_mobile_journey(self, page):
        from playwright.sync_api import expect
        expect(page.locator("[data-lpp-journey]")).to_be_hidden()
        journey = page.locator("#mobile-lumis-workflow")
        expect(journey).to_be_visible()
        expect(journey.locator(".lpm-simple-steps li")).to_have_text(
            ["Inquiry", "Book", "Capture", "Refine", "Deliver"])
        expect(journey.get_by_role("link", name="Explore Business Hub")).to_have_attribute(
            "href", reverse("core:business_hub"))
        self.assertTrue(journey.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))

    def _assert_mobile_intelligence(self, page):
        from playwright.sync_api import expect
        expect(page.locator("[data-lpp-intelligence]")).to_be_hidden()
        rail = page.locator(".lpm-simple-intel-rail")
        expect(rail).to_be_visible()
        expect(rail.locator("a strong")).to_have_text(
            ["Face discovery", "Semantic search", "Intelligent culling", "Editing assistance"])
        for index, route in enumerate(("ai_engine:photo_search", "ai_engine:photo_search",
                                       "ai_engine:editing_culling", "ai_engine:editing_culling")):
            expect(rail.locator("a").nth(index)).to_have_attribute("href", reverse(route))
        expect(rail.locator("a small")).to_have_text(
            ["In development", "In development", "Planned", "Planned"])
        expect(rail).to_have_css("overflow-x", "auto")
        self.assertTrue(rail.evaluate("(el) => el.scrollWidth > el.clientWidth"))
        rail.focus()
        expect(rail).to_be_focused()
        rail.evaluate("(el) => { el.scrollLeft = el.scrollWidth; }")
        self.assertGreater(rail.evaluate("(el) => el.scrollLeft"), 0)

    def _assert_mobile_marketplace(self, page):
        from playwright.sync_api import expect
        expect(page.locator("[data-lpp-market]")).to_be_hidden()
        root = page.locator("#mobile-marketplace-experience")
        expect(root).to_be_visible()
        expect(root.get_by_role("link", name="Find a photographer")).to_have_attribute(
            "href", reverse("marketplace:find_photographer"))
        expect(root.get_by_role("link", name="Find a photographer")).to_have_css(
            "background-color", "rgb(208, 0, 0)")
        expect(root.locator("img")).to_be_visible()
        self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))

    def _home_gallery_link(self, page, key, width):
        if width < 768:
            return page.locator(".lpm-simple-gallery-rail").locator(
                f'a[href="{reverse("core:gallery_demo", args=[key])}"]')
        return page.locator(f'[data-showroom-design="{key}"]')

    def test_story_selection_keyboard_wrap_and_mobile_visibility(self):
        from playwright.sync_api import expect
        for width, height in ((1440, 900), (390, 844), (320, 720)):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    hero = page.locator("[data-lpp-hero]")
                    expect(hero.locator('[data-lpp-story="platform"]')).to_be_visible()
                    expect(hero.locator("[data-lpp-story]:visible")).to_have_count(1)
                    expect(hero.locator("template[data-lpp-picture]")).to_have_count(3)
                    hero.locator('[data-lpp-select="clients"]').click()
                    expect(hero.locator('[data-lpp-story="clients"]')).to_be_visible()
                    expect(hero.locator("template[data-lpp-picture]")).to_have_count(2)
                    expect(hero.locator('[data-lpp-story="platform"]')).to_be_hidden()
                    hero.locator('[data-lpp-select="clients"]').press("End")
                    expect(hero.locator('[data-lpp-story="marketplace"]')).to_be_visible()
                    hero.locator("[data-lpp-next]").click()
                    expect(hero.locator('[data-lpp-story="platform"]')).to_be_visible()
                    expect(hero.locator("[data-lpp-counter]")).to_have_text("01 / 04")
                    self.assertTrue(hero.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    if width < 768:
                        expect(page.locator(".lp-mobile-home")).to_be_visible()
                        expect(page.locator("#main-content > .lumis-photo-match")).to_be_hidden()
                finally:
                    context.close()

    def test_no_javascript_has_initial_story_and_audience_links(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(java_script_enabled=False)
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:index"))
            hero = page.locator("[data-lpp-hero]")
            expect(hero.locator('[data-lpp-story="platform"]')).to_be_visible()
            expect(hero.locator("[data-lpp-hero-fallback] a")).to_have_count(4)
            expect(hero.locator("[data-lpp-hero-controls]").first).to_be_hidden()
        finally:
            context.close()


    def test_public_conversion_actions_share_explore_tools_red(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 1440, "height": 900},
                                           reduced_motion="reduce")
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:index"))
            hero = page.locator("[data-lpp-hero]")
            def assert_red(locator):
                expect(locator).to_have_css("background-color", "rgb(208, 0, 0)")
                expect(locator).to_have_css("color", "rgb(255, 255, 255)")
            assert_red(page.locator(".lpp-nav__actions a.lpp-button"))
            assert_red(hero.locator('[data-lpp-story="platform"] .lpp-button--primary').first)
            hero.locator('[data-lpp-select="clients"]').click()
            page.mouse.move(0, 0)
            assert_red(hero.locator('[data-lpp-story="clients"] .lpp-button--primary'))
            hero.locator('[data-lpp-select="marketplace"]').click()
            page.mouse.move(0, 0)
            assert_red(hero.locator('[data-lpp-story="marketplace"] .lpp-button--primary'))
            assert_red(page.locator(".lp-ai__cta"))
            page.goto(self.live_server_url + reverse("core:pricing"))
            assert_red(page.locator(".lpp-nav__actions a.lpp-button"))
        finally:
            context.close()


    def test_platform_showcase_and_hero_actions_on_desktop_and_phone(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    hero = page.locator('[data-lpp-story="platform"] .lpp-hero__actions')
                    start = hero.get_by_role("link", name="Start free")
                    find = hero.get_by_role("link", name="Find my photos")
                    expect(start).to_be_visible()
                    expect(find).to_be_visible()
                    self.assertLess(abs(start.bounding_box()["y"] - find.bounding_box()["y"]), 2)
                    showcase = page.locator("[data-lpp-showcase]")
                    if width < 768:
                        expect(showcase).to_be_hidden()
                        tiles = page.locator(".lpm-simple-tiles")
                        expect(tiles).to_be_visible()
                        expect(tiles.locator("a strong")).to_have_text(
                            ["Galleries", "Clients & bookings", "Contracts & invoices", "Team & automation"])
                        for index, route in enumerate(("galleries:client_galleries",
                                                       "core:business_hub_client_crm",
                                                       "core:business_hub_invoices_payments",
                                                       "core:business_hub_workflow_automation")):
                            expect(tiles.locator("a").nth(index)).to_have_attribute("href", reverse(route))
                        expect(page.locator(".lpm-simple-dashboard")).to_be_visible()
                        expect(page.get_by_role("link", name="Explore the platform", exact=True)).to_have_attribute(
                            "href", reverse("core:products"))
                        self.assertTrue(tiles.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                        continue
                    expect(showcase).to_be_visible()
                    expect(showcase.locator("[data-lpp-module-panel]:visible")).to_have_count(1)
                    for key in ("clients", "bookings", "galleries", "financials", "automation"):
                        button = showcase.locator(f'[data-lpp-module="{key}"]')
                        button.click()
                        expect(button).to_have_attribute("aria-pressed", "true")
                        expect(showcase.locator(f'[data-lpp-module-panel="{key}"]')).to_be_visible()
                        expect(showcase.locator("[data-lpp-module-panel]:visible")).to_have_count(1)
                    showcase.locator('[data-lpp-module="automation"]').press("Home")
                    expect(showcase.locator('[data-lpp-module-panel="overview"]')).to_be_visible()
                    self.assertTrue(showcase.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                finally:
                    context.close()


    def test_intelligence_demos_are_interactive_on_desktop_and_mobile(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    if width < 768:
                        self._assert_mobile_intelligence(page)
                        continue
                    root = page.locator("[data-lpp-intelligence]")
                    expect(root).to_be_visible()
                    expect(root.locator("[data-intel-panel]:visible")).to_have_count(1)
                    root.locator('[data-intel-tab="semantic"]').click()
                    root.locator('[data-intel-query="sunset"]').click()
                    expect(root.locator('[data-intel-results="sunset"]')).to_be_visible()
                    expect(root.locator('[data-intel-results="wedding"]')).to_be_hidden()
                    root.locator('[data-intel-tab="culling"]').click()
                    expect(root.locator("[data-intel-count]")).to_have_text("3 of 6 selected")
                    root.locator("[data-intel-keeper]").first.click()
                    expect(root.locator("[data-intel-count]")).to_have_text("2 of 6 selected")
                    root.locator('[data-intel-tab="editing"]').click()
                    slider = root.locator("[data-intel-range]")
                    slider.fill("75")
                    expect(root.locator("[data-intel-compare]")).to_have_attribute("style", "--split: 75%;")
                    root.locator('[data-intel-tab="editing"]').press("Home")
                    expect(root.locator('[data-intel-panel="face"]')).to_be_visible()
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                finally:
                    context.close()

    def test_intelligence_no_javascript_fallback(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(java_script_enabled=False)
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:index"))
            root = page.locator("[data-lpp-intelligence]")
            expect(root.locator('[data-intel-panel="face"]')).to_be_visible()
            expect(root.locator("[data-intel-tabs]")).to_be_hidden()
            expect(root.locator("[data-intel-fallback] a")).to_have_count(2)
        finally:
            context.close()


    def test_workflow_journey_navigation_and_responsive_layout(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    if width < 768:
                        self._assert_mobile_journey(page)
                        continue
                    root = page.locator("[data-lpp-journey]")
                    expect(root).to_be_visible()
                    expect(root.locator("[data-journey-panel]:visible")).to_have_count(1)
                    expect(root.locator("[data-journey-prev]")).to_be_disabled()
                    for index, key in enumerate(("inquiry", "booking", "contracts", "capture",
                                                "refine", "delivery", "payment"), 1):
                        button = root.locator(f'[data-journey-step="{key}"]')
                        button.click()
                        expect(button).to_have_attribute("aria-pressed", "true")
                        expect(root.locator(f'[data-journey-panel="{key}"]')).to_be_visible()
                        expect(root.locator("[data-journey-panel]:visible")).to_have_count(1)
                        expect(root.locator("[data-journey-counter]")).to_have_text(f"{index:02d} / 07")
                        expect(root.get_by_role("progressbar")).to_have_attribute("aria-valuenow", str(index))
                    expect(root.locator("[data-journey-next]")).to_be_disabled()
                    root.locator('[data-journey-step="payment"]').press("Home")
                    expect(root.locator('[data-journey-panel="inquiry"]')).to_be_visible()
                    root.locator('[data-journey-panel="inquiry"] [data-journey-next-link]').click()
                    expect(root.locator('[data-journey-panel="booking"]')).to_be_visible()
                    root.locator("[data-journey-prev]").click()
                    expect(root.locator('[data-journey-panel="inquiry"]')).to_be_visible()
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                finally:
                    context.close()

    def test_workflow_journey_without_javascript(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(java_script_enabled=False, viewport={"width": width, "height": 844})
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    if width < 768:
                        self._assert_mobile_journey(page)
                    else:
                        root = page.locator("[data-lpp-journey]")
                        expect(root.locator("[data-journey-panel]:visible")).to_have_count(7)
                        expect(root.locator("[data-journey-controls]").first).to_be_hidden()
                        expect(root.locator('[data-journey-next-link="booking"]')).to_have_attribute("href", "#lpp-journey-booking")
                finally:
                    context.close()


    def test_homepage_prioritizes_only_initial_hero_image(self):
        from playwright.sync_api import expect
        for width, height in ((390, 844), (1440, 900)):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    images = []
                    page.on("request", lambda req: images.append(req.url) if req.resource_type == "image" else None)
                    page.goto(self.live_server_url + reverse("core:index"))
                    first = page.locator('[data-lpp-story="platform"] img')
                    expect(first).to_have_attribute("fetchpriority", "high")
                    expect(first).to_have_attribute("loading", "eager")
                    page.wait_for_function("document.querySelector('[data-lpp-story=platform] img').naturalWidth > 0")
                    self.assertEqual(page.locator('[data-lpp-story]:not([data-lpp-story="platform"]) > template[data-lpp-picture]').count(), 3)
                    self.assertEqual(page.locator('link[rel=preload][as=image][fetchpriority=high]').count(), 2)
                    initial = [url for url in images if "hero-ai-photography-platform" in url]
                    self.assertEqual(len(set(initial)), 1, initial)
                    for name in ("hero-client-photo-discovery", "hero-photographer-workspace", "hero-photographer-marketplace"):
                        self.assertFalse(any(name in url for url in images), images)
                    page.locator('[data-lpp-select="clients"]').click()
                    selected = page.locator('[data-lpp-story="clients"] img')
                    expect(selected).to_be_visible()
                    page.wait_for_function("document.querySelector('[data-lpp-story=clients] img').naturalWidth > 0")
                finally:
                    context.close()

    def test_all_homepage_story_images_load_at_desktop_and_mobile_sizes(self):
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, expect
        for width, height in ((1440, 900), (390, 844)):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    def check_images(scope):
                        # Freeze the visible cohort: nth-based :visible locators
                        # can be reindexed when mobile chrome reacts to scrolling.
                        # Keep the original DOM nodes even if their visibility changes.
                        for image in scope.locator("img:visible").element_handles():
                            source = image.evaluate("(img) => img.currentSrc || img.src")
                            # Native scrolling triggers lazy loading without waiting
                            # for a temporarily hidden image to become actionable.
                            image.evaluate(
                                "(img) => img.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'})"
                            )
                            try:
                                page.wait_for_function("(img) => img.complete", arg=image, timeout=15000)
                            except PlaywrightTimeoutError as exc:
                                self.fail(f"Homepage image did not finish loading: {source}: {exc}")
                            self.assertGreater(image.evaluate("(img) => img.naturalWidth"), 0,
                                               image.evaluate("(img) => img.currentSrc || img.src") or source)
                    # Check header, footer and initial visible body images.
                    check_images(page.locator("body"))
                    chapters = (
                        ("data-lpp-select", "data-lpp-story", ("platform", "clients", "photographers", "marketplace")),
                        ("data-lpp-module", "data-lpp-module-panel", ("overview", "clients", "bookings", "galleries", "financials", "automation")),
                        ("data-intel-tab", "data-intel-panel", ("face", "semantic", "culling", "editing")),
                        ("data-journey-step", "data-journey-panel", ("inquiry", "booking", "contracts", "capture", "refine", "delivery", "payment")),
                    )
                    for controls, panels, keys in (chapters if width >= 768 else chapters[:1]):
                        for key in keys:
                            with self.subTest(section=controls, chapter=key):
                                page.locator(f'[{controls}="{key}"]').click()
                                panel = page.locator(f'[{panels}="{key}"]')
                                expect(panel).to_be_visible()
                                check_images(panel)
                    if width >= 768:
                        page.locator('[data-intel-tab="semantic"]').click()
                        for query in ("wedding", "sunset", "details"):
                            page.locator(f'[data-intel-query="{query}"]').click()
                            check_images(page.locator(f'[data-intel-results="{query}"]'))
                    else:
                        check_images(page.locator(".lpm-simple-home"))
                finally:
                    context.close()


    def test_gallery_showroom_layout_filter_favorites_and_viewer(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    home = page.locator("[data-lpp-showroom]")
                    expect(home.locator("[data-showroom-design]")).to_have_count(4)
                    expect(home.locator("[data-showroom-gallery]")).to_have_count(0)
                    if width < 768:
                        expect(home).to_be_hidden()
                        expect(page.locator(".lpm-simple-gallery-rail a")).to_have_count(4)
                        expect(page.locator(".lpm-simple-gallery-rail")).to_be_visible()
                    for key in ("standard", "story", "masonry", "cinematic"):
                        self._home_gallery_link(page, key, width).click()
                        expect(page).to_have_url(self.live_server_url + reverse("core:gallery_demo", args=[key]))
                        root = page.locator("[data-lpp-showroom]")
                        expect(root.locator("[data-showroom-gallery]")).to_have_attribute("data-layout", key)
                        expect(root.locator("[data-showroom-photo]:visible")).to_have_count(8)
                        self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                        root.get_by_role("link", name="Back to gallery designs").click()
                        expect(page).to_have_url(self.live_server_url + reverse("core:index") + "#gallery-showroom")
                    self._home_gallery_link(page, "standard", width).click()
                    root = page.locator("[data-lpp-showroom]")
                    root.locator('[data-showroom-filter="ceremony"]').click()
                    expect(root.locator("[data-showroom-photo]:visible")).to_have_count(2)
                    root.locator("[data-showroom-photo]:visible [data-showroom-favorite]").first.click()
                    expect(root.locator("[data-showroom-favorite-count]")).to_have_text("1")
                    root.locator('[data-showroom-filter="favorites"]').click()
                    expect(root.locator("[data-showroom-photo]:visible")).to_have_count(1)
                    root.locator("[data-showroom-photo]:visible [data-showroom-open]").click()
                    viewer = root.locator("[data-showroom-viewer]")
                    expect(viewer).to_be_visible()
                    expect(viewer.locator("[data-showroom-large]")).to_have_js_property("complete", True)
                    self.assertGreater(viewer.locator("[data-showroom-large]").evaluate("(img) => img.naturalWidth"), 0)
                    expect(viewer.locator("[data-showroom-viewer-count]")).to_have_text("1 / 1")
                    page.keyboard.press("Escape")
                    expect(viewer).to_be_hidden()
                    root.locator("[data-showroom-photo]:visible [data-showroom-favorite]").click()
                    expect(root.locator("[data-showroom-empty]")).to_be_visible()
                    root.locator('[data-showroom-filter="all"]').click()
                    expect(root.locator("[data-showroom-photo]:visible")).to_have_count(8)
                finally:
                    context.close()

    def test_gallery_showroom_without_javascript(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(java_script_enabled=False, viewport={"width": 390, "height": 844})
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:index"))
            self._home_gallery_link(page, "story", 390).click()
            expect(page).to_have_url(self.live_server_url + reverse("core:gallery_demo", args=["story"]))
            root = page.locator("[data-lpp-showroom]")
            expect(root.locator("[data-showroom-gallery]")).to_have_attribute("data-layout", "story")
            expect(root.locator("[data-showroom-photo]:visible")).to_have_count(8)
            expect(root.locator("[data-showroom-interactive]")).to_be_hidden()
            root.get_by_role("link", name="Back to gallery designs").click()
            expect(page.locator(".lpm-simple-gallery-rail a")).to_have_count(4)
            expect(page.locator(".lpm-simple-gallery-rail")).to_be_visible()
        finally:
            context.close()


    def test_marketplace_sample_filters_keyboard_and_mobile_layout(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    if width < 768:
                        self._assert_mobile_marketplace(page)
                        continue
                    root = page.locator("[data-lpp-market]")
                    expect(root).to_be_visible()
                    expect(root.locator("[data-market-card]:visible")).to_have_count(6)
                    for key in ("wedding", "portrait", "events"):
                        button = root.locator(f'[data-market-category="{key}"]')
                        button.click()
                        expect(button).to_have_attribute("aria-pressed", "true")
                        expect(root.locator("[data-market-card]:visible")).to_have_count(2)
                        expect(root.locator(f'[data-market-card="{key}"]:visible')).to_have_count(2)
                        expect(root.locator("[data-market-count]")).to_have_text("2 sample portfolios")
                        self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    root.locator('[data-market-category="events"]').press("Home")
                    expect(root.locator('[data-market-category="all"]')).to_be_focused()
                    expect(root.locator("[data-market-card]:visible")).to_have_count(6)
                    root.locator('[data-market-category="all"]').press("ArrowRight")
                    expect(root.locator('[data-market-category="wedding"]')).to_be_focused()
                    expect(root.locator('[data-market-card="wedding"]:visible')).to_have_count(2)
                    link = root.get_by_role("link", name="Find a photographer")
                    expect(link).to_have_attribute("href", reverse("marketplace:find_photographer"))
                    expect(link).to_have_css("background-color", "rgb(208, 0, 0)")
                    expect(root.get_by_role("link", name="Join as a photographer")).to_have_attribute(
                        "href", reverse("accounts:get-started"))
                finally:
                    context.close()

    def test_marketplace_without_javascript(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(java_script_enabled=False, viewport={"width": width, "height": 844})
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    if width < 768:
                        self._assert_mobile_marketplace(page)
                    else:
                        root = page.locator("[data-lpp-market]")
                        expect(root).to_be_visible()
                        expect(root.locator("[data-market-filters]")).to_be_hidden()
                        expect(root.locator("[data-market-card]:visible")).to_have_count(6)
                        expect(root.get_by_role("link", name="Find a photographer")).to_have_attribute(
                            "href", reverse("marketplace:find_photographer"))
                finally:
                    context.close()


    @staticmethod
    def _seed_browser_pricing_catalog():
        # StaticLiveServerTestCase flushes tables between test methods.
        # Recreate the relevant commercial records rather than depend on
        # data migrations having run immediately before this test.
        from apps.billing.models import Plan, PlanPrice

        for index, (code, name, monthly, annual) in enumerate((
            ("free", "Free", 0, None),
            ("pro", "Pro", 2000, 19200),
            ("studio", "Studio", 3800, 36000),
            ("enterprise", "Enterprise", None, None),
        ), 1):
            plan, _ = Plan.objects.update_or_create(
                code=code,
                defaults={"name": name, "sort_order": index, "is_active": True,
                          "is_public": True, "customer_selectable": code == "free"},
            )
            prices = (("custom", None),) if code == "enterprise" else (
                (("monthly", monthly),) if annual is None else
                (("monthly", monthly), ("annual", annual))
            )
            for interval, amount in prices:
                PlanPrice.objects.update_or_create(
                    plan=plan, billing_interval=interval, currency="USD",
                    defaults={"amount_cents": amount, "is_active": True, "checkout_enabled": False},
                )

    def test_shared_pricing_toggle_comparison_and_responsive_layout(self):
        from playwright.sync_api import expect
        for route in ("core:index", "core:pricing"):
            for width in (1440, 390, 320):
                with self.subTest(route=route, width=width):
                    context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                       reduced_motion="reduce")
                    try:
                        page = context.new_page()
                        page.goto(self.live_server_url + reverse(route))
                        root = page.locator("[data-lpp-pricing]")
                        expect(root).to_be_visible()
                        expect(root.locator("[data-pricing-plan]")).to_have_count(4)
                        pro = root.locator('[data-pricing-plan="pro"]')
                        expect(pro.locator("[data-plan-price]")).to_have_text("$20 / month")
                        annual = root.locator('[data-billing-option="annual"]')
                        annual.click()
                        expect(annual).to_have_attribute("aria-pressed", "true")
                        expect(pro.locator("[data-plan-price]")).to_have_text("$16 / month · billed annually at $192")
                        expect(pro.locator("[data-plan-savings]")).to_have_text("Save $48 per year")
                        expect(pro.locator("[data-plan-savings]")).to_be_visible()
                        expect(pro.get_by_text("Coming soon", exact=True)).to_be_visible()
                        expect(pro.get_by_role("link")).to_have_count(0)
                        annual.press("ArrowLeft")
                        monthly = root.locator('[data-billing-option="monthly"]')
                        expect(monthly).to_be_focused()
                        expect(monthly).to_have_attribute("aria-pressed", "true")
                        expect(pro.locator("[data-plan-savings]")).to_be_hidden()
                        comparison = root.locator("#pricing-comparison")
                        comparison.locator("summary").click()
                        expect(comparison.locator("table")).to_be_visible()
                        self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                        free = root.locator('[data-pricing-plan="free"]').get_by_role("link", name="Start Free")
                        expect(free).to_have_attribute("href", reverse("accounts:get-started"))
                        expect(free).to_have_css("background-color", "rgb(208, 0, 0)")
                    finally:
                        context.close()

    def test_shared_pricing_without_javascript(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(java_script_enabled=False, viewport={"width": 390, "height": 844})
        try:
            page = context.new_page()
            for route in ("core:index", "core:pricing"):
                page.goto(self.live_server_url + reverse(route))
                expect(page.locator("#preloader")).to_be_hidden()
                root = page.locator("[data-lpp-pricing]")
                expect(root.locator("[data-pricing-toggle]")).to_be_hidden()
                expect(root.locator('[data-pricing-plan="pro"] [data-plan-price]')).to_have_text("$20 / month")
                summary = root.locator("#pricing-comparison summary")
                summary.click()
                expect(root.locator("#pricing-comparison")).to_have_attribute("open", "")
                expect(root.locator("#pricing-comparison table")).to_be_visible()
                expect(root.locator("#pricing-comparison table")).to_contain_text("$16 / month · billed annually at $192")
                summary.click()
                expect(root.locator("#pricing-comparison table")).to_be_hidden()
                if route == "core:pricing":
                    faq = page.locator(".lpp-pricing-faq__items details").first
                    faq.locator("summary").click()
                    expect(faq.locator("p")).to_be_visible()
        finally:
            context.close()


    def test_closing_and_footer_responsive_conversion_paths(self):
        from playwright.sync_api import expect
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    ending = page.locator("[data-lpp-ending]")
                    footer = page.locator("[data-lpp-footer]")
                    if width < 768:
                        expect(ending).to_be_hidden()
                        mobile_ending = page.locator(".lpm-simple-closing")
                        expect(mobile_ending).to_be_visible()
                        start = mobile_ending.get_by_role("link", name="Get started")
                        expect(start).to_have_attribute("href", reverse("accounts:get-started"))
                        expect(start).to_have_css("background-color", "rgb(208, 0, 0)")
                        expect(footer.locator(".lpp-footer__brand img")).to_be_visible()
                        expect(footer.locator(".lpp-footer__brand > p")).to_have_text("Photography, connected.")
                        expect(footer.get_by_role("navigation", name="Footer navigation", exact=True, include_hidden=True)).to_be_hidden()
                        essential = footer.get_by_role("navigation", name="Essential footer navigation", exact=True)
                        expect(essential).to_be_visible()
                        expect(essential.get_by_role("link")).to_have_count(8)
                        expect(footer.get_by_role("navigation", name="Legal and accessibility")).to_be_visible()
                        for root in (mobile_ending, footer):
                            self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                        essential.get_by_role("link", name="Pricing", exact=True).click()
                        expect(page).to_have_url(self.live_server_url + reverse("core:pricing"))
                        expect(page.locator("[data-lpp-footer]")).to_be_visible()
                        continue
                    expect(ending).to_be_visible()
                    expect(footer).to_be_visible()
                    logo = footer.locator(".lpp-footer__brand img")
                    expect(logo).to_be_visible()
                    self.assertGreaterEqual(logo.bounding_box()["width"], 180)
                    expect(footer.locator(".lpp-footer__brand a > span")).to_have_count(0)
                    expect(ending.locator("[data-ending-path]")).to_have_count(3)
                    for label, route in (("Start free", "accounts:get-started"),
                                         ("Find my photos", "accounts:find-photos-placeholder"),
                                         ("Find a photographer", "marketplace:find_photographer"),
                                         ("Explore tools", "core:for_photographers")):
                        link = ending.get_by_role("link", name=label, exact=True)
                        expect(link).to_have_attribute("href", reverse(route))
                        expect(link).to_have_css("background-color", "rgb(208, 0, 0)")
                    for root in (ending, footer):
                        self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    expect(footer.get_by_role("navigation", name="Footer navigation", exact=True, include_hidden=True)).to_be_visible()
                    expect(footer.get_by_role("navigation", name="Legal and accessibility")).to_be_visible()
                    footer.get_by_role("link", name="Pricing", exact=True).click()
                    expect(page).to_have_url(self.live_server_url + reverse("core:pricing"))
                    expect(page.locator("[data-lpp-footer]")).to_be_visible()
                    expect(page.locator("[data-lpp-ending]")).to_have_count(0)
                finally:
                    context.close()

    def test_public_footer_without_javascript(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(java_script_enabled=False, viewport={"width": 390, "height": 844})
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:index"))
            expect(page.locator("#preloader")).to_be_hidden()
            footer = page.locator("[data-lpp-footer]")
            expect(footer).to_be_visible()
            essential = footer.get_by_role("navigation", name="Essential footer navigation", exact=True)
            expect(essential).to_be_visible()
            expect(essential.get_by_role("link")).to_have_count(8)
            expect(footer.get_by_role("navigation", name="Legal and accessibility")).to_be_visible()
            essential.get_by_role("link", name="Resources").click()
            expect(page).to_have_url(self.live_server_url + reverse("core:resources"))
            expect(page.locator("[data-lpp-footer]")).to_be_visible()
        finally:
            context.close()


    def test_public_responsive_accessibility_matrix(self):
        from playwright.sync_api import expect
        # Cover the mobile/desktop navigation breakpoint as well as tablets
        # and short landscape viewports, in addition to earlier phone tests.
        for width, height in ((320, 720), (667, 375), (768, 1024),
                              (1024, 768), (1279, 800), (1280, 800), (1440, 900)):
            with self.subTest(width=width, height=height):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    for route in ("core:index", "core:pricing"):
                        page.goto(self.live_server_url + reverse(route))
                        nav = page.locator("[data-lpp-navigation]")
                        expect(nav).to_have_attribute("data-lpp-enhanced", "")
                        expect(page.locator("#preloader")).to_be_hidden()
                        expect(page.locator("[data-lpp-footer]")).to_be_visible()
                        expect(page.locator("main h1")).to_have_count(1)
                        self.assertTrue(page.evaluate("""() =>
                            document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"""),
                            f"Document overflows at {width}x{height} on {route}")
                        roots = page.locator("#main-content > section:visible, [data-lpp-footer]")
                        for root in roots.all():
                            self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"),
                                            f"Section overflows at {width}x{height} on {route}")
                        toggle = nav.locator(".lpp-nav__toggle")
                        if width <= 1279:
                            expect(toggle).to_be_visible()
                            toggle.click()
                            expect(toggle).to_have_attribute("aria-expanded", "true")
                        else:
                            expect(toggle).to_be_hidden()
                        products = nav.locator('summary[aria-controls="lpp-nav-products"]')
                        products.focus()
                        products.press("Enter")
                        expect(nav.locator("#lpp-nav-products")).to_be_visible()
                        self.assertTrue(nav.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                        products.press("Escape")
                        expect(nav.locator("#lpp-nav-products")).to_be_hidden()
                        expect(products).to_be_focused()
                        if width <= 1279:
                            products.press("Escape")
                            expect(toggle).to_be_focused()
                            expect(toggle).to_have_attribute("aria-expanded", "false")
                finally:
                    context.close()

    def test_keyboard_skip_link_and_fixed_header_focus(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 390, "height": 844},
                                           reduced_motion="reduce")
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:index"))
            expect(page.locator("[data-lpp-navigation]")).to_have_attribute("data-lpp-enhanced", "")
            page.keyboard.press("Tab")
            skip = page.get_by_role("link", name="Skip to main content")
            expect(skip).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.locator("#main-content")).to_be_focused()
            link = page.locator(".lpm-simple-closing").get_by_role("link", name="Get started", exact=True)
            # Put the control beneath the fixed header, then focus normally.
            link.evaluate("""el => {
                const header = document.querySelector('[data-lpp-navigation]');
                window.scrollBy(0, el.getBoundingClientRect().top - header.getBoundingClientRect().bottom + 10);
            }""")
            link.focus()
            expect(link).to_be_focused()
            self.assertTrue(link.evaluate("""el => el.getBoundingClientRect().top >=
                document.querySelector('[data-lpp-navigation]').getBoundingClientRect().bottom"""))
        finally:
            context.close()

    def test_viewer_keyboard_boundaries_and_pricing_announcements(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 390, "height": 844},
                                           reduced_motion="reduce")
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:index"))
            self._home_gallery_link(page, "standard", 390).click()
            showroom = page.locator("[data-lpp-showroom]")
            showroom.locator('[data-showroom-filter="ceremony"]').click()
            opener = showroom.locator("[data-showroom-photo]:visible [data-showroom-open]").first
            opener.click()
            viewer = showroom.locator("[data-showroom-viewer]")
            close = viewer.locator("[data-showroom-close]")
            next_photo = viewer.locator("[data-showroom-next]")
            expect(close).to_be_focused()
            next_photo.focus()
            next_photo.press("ArrowRight")
            expect(next_photo).to_be_disabled()
            expect(close).to_be_focused()
            expect(viewer.locator("[data-showroom-viewer-status]")).to_contain_text("photo 2 of 2")
            page.keyboard.press("Escape")
            expect(viewer).to_be_hidden()
            expect(opener).to_be_focused()
            page.goto(self.live_server_url + reverse("core:index"))
            pricing = page.locator("[data-lpp-pricing]")
            annual = pricing.locator('[data-billing-option="annual"]')
            annual.focus()
            annual.press("Enter")
            expect(pricing.locator("[data-pricing-announcement]")).to_contain_text("Pro: $16 / month")
        finally:
            context.close()


    def test_lean_public_shell_loads_only_modern_scripts_and_back_to_top(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 390, "height": 844},
                                           reduced_motion="reduce")
        try:
            page = context.new_page()
            page.add_init_script("""
                (() => {
                    window.leanStartupScrollReads = 0;
                    const descriptor = Object.getOwnPropertyDescriptor(window, 'scrollY');
                    const nativeGet = descriptor?.get;
                    Object.defineProperty(window, 'scrollY', {
                        configurable: true,
                        get() {
                            if (document.currentScript?.src.includes('/js/public_lean_shell.js')) {
                                window.leanStartupScrollReads++;
                            }
                            return nativeGet ? nativeGet.call(window) : window.pageYOffset;
                        },
                    });
                })();
            """)
            scripts, stylesheets, fonts, errors = [], [], [], []
            def record_request(request):
                if request.resource_type == "script":
                    scripts.append(request.url)
                elif request.resource_type == "stylesheet":
                    stylesheets.append(request.url)
                elif request.resource_type == "font":
                    fonts.append(request.url)
            page.on("request", record_request)
            page.on("pageerror", lambda error: errors.append(str(error)))
            for route, args in (("core:index", []), ("core:pricing", []),
                                ("core:products", []), ("core:gallery_demo", ["standard"])):
                scripts.clear()
                stylesheets.clear()
                fonts.clear()
                page.goto(self.live_server_url + reverse(route, args=args))
                page.evaluate("document.fonts.ready")
                self.assertEqual(page.evaluate("window.leanStartupScrollReads"), 0)
                expect(page.locator("[data-lpp-navigation]")).to_have_attribute("data-lpp-enhanced", "")
                expect(page.locator("#preloader")).to_have_count(0)
                self.assertFalse(any("/plugins/" in url or "/js/theme.js" in url
                                     or "/js/jquery-" in url for url in scripts), scripts)
                self.assertTrue(any("/css/public_core.bundle.css" in url for url in stylesheets), stylesheets)
                shell_name = {
                    "core:index": "public_catalog_shell.bundle.css",
                    "core:pricing": "public_pricing.bundle.css",
                }.get(route, "public_shell.bundle.css")
                self.assertTrue(any("/css/" + shell_name in url for url in stylesheets), stylesheets)
                if route in ("core:index", "core:pricing"):
                    self.assertFalse(any("/css/public_shell.bundle.css" in url for url in stylesheets), stylesheets)
                if route == "core:pricing":
                    self.assertFalse(any("/css/public_pricing_experience.css" in url for url in stylesheets), stylesheets)
                self.assertFalse(any(name in url for url in stylesheets for name in
                    ("/css/public_foundation.css", "/css/public_fonts.css", "/css/public_icons.css")), stylesheets)
                self.assertFalse(any("fonts.googleapis.com" in url or "bootstrap-icons.css" in url
                                     for url in stylesheets), stylesheets)
                self.assertFalse(any("fonts.gstatic.com" in url or "bootstrap-icons" in url for url in fonts), fonts)
                self.assertFalse(page.locator("html").evaluate("(el) => el.hasAttribute('data-lpp-icon-fallback')"))
                missing = page.locator('[class^="bi-"], [class*=" bi-"]').evaluate_all(
                    "(els) => els.filter(el => !getComputedStyle(el, '::before').getPropertyValue('--lpp-icon-shape').trim()).map(el => el.className)")
                self.assertEqual(missing, [])
                legacy_css = ("/css/main.css", "/css/bootstrap.min.css", "/css/global.css",
                              "/css/components.css", "/css/style.css", "/css/header.css",
                              "/css/footer.css", "/css/light.css", "/css/animation.css")
                self.assertFalse(any("/plugins/" in url or any(name in url for name in legacy_css)
                                     for url in stylesheets), stylesheets)
                self.assertEqual(page.locator("body").evaluate("(el) => getComputedStyle(el).marginTop"), "0px")
                # Some compact mobile routes cannot scroll past the existing
                # 800px reveal threshold. Exercise the actual reachable range.
                max_scroll = page.evaluate("document.scrollingElement.scrollHeight - document.scrollingElement.clientHeight")
                page.evaluate("window.scrollTo({top: document.scrollingElement.scrollHeight, behavior: 'instant'})")
                page.wait_for_function("(maximum) => Math.abs(window.scrollY - maximum) <= 1", arg=max_scroll)
                top = page.locator("[data-lpp-back-to-top]")
                if max_scroll > 800:
                    expect(top).to_be_visible()
                    top.get_by_role("link", name="Back to top").click()
                    expect(page.locator("#main-content")).to_be_focused()
                    self.assertLessEqual(page.evaluate("window.scrollY"), 1)
                    expect(top).to_be_hidden()
                else:
                    expect(top).to_be_hidden()
            self.assertEqual(errors, [])
        finally:
            context.close()



    def test_account_entry_native_scripts_and_password_visibility(self):
        from playwright.sync_api import expect
        for width in (390, 1440):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   reduced_motion="reduce")
                try:
                    page = context.new_page()
                    scripts, errors = [], []
                    page.on("request", lambda req: scripts.append(req.url) if req.resource_type == "script" else None)
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    for route in ("accounts:get-started", "accounts:login", "accounts:client-signup",
                                  "accounts:photographer-signup", "accounts:password-reset",
                                  "accounts:password-reset-done", "accounts:password-reset-complete",
                                  "accounts:verification-pending"):
                        scripts.clear()
                        page.goto(self.live_server_url + reverse(route))
                        expect(page.locator("[data-lpp-navigation]")).to_have_attribute("data-lpp-enhanced", "")
                        expect(page.locator("#preloader, #bnz-pointer")).to_have_count(0)
                        expect(page.locator("#main-content h1").first).to_be_visible()
                        self.assertFalse(any("/js/jquery-" in url or "/js/theme.js" in url
                                             or "/plugins/isotope/" in url or "/js/bootstrap.min.js" in url
                                             for url in scripts), scripts)
                        if route in ("accounts:login", "accounts:client-signup", "accounts:photographer-signup"):
                            password = page.locator("[data-password-visibility] input[type=password]").first
                            expect(password).to_be_visible()
                            field = page.locator("#" + password.get_attribute("id"))
                            control = field.locator("..").locator(".lumis-password-toggle")
                            field.fill("Example-password-123")
                            control.click()
                            expect(control).to_have_attribute("aria-pressed", "true")
                            expect(field).to_have_attribute("type", "text")
                            expect(field).to_have_value("Example-password-123")
                            control.click()
                            expect(field).to_have_attribute("type", "password")
                        if route == "accounts:login" and width >= 768:
                            carousel = page.locator("[data-login-carousel]")
                            expect(carousel.locator(".swiper-slide-active")).to_be_visible()
                            before = carousel.evaluate("(el) => el.swiper.realIndex")
                            carousel.locator(".swiper-button-next").click()
                            self.assertNotEqual(carousel.evaluate("(el) => el.swiper.realIndex"), before)
                        else:
                            self.assertFalse(any("/plugins/" in url for url in scripts), scripts)
                    self.assertEqual(errors, [])
                finally:
                    context.close()

    def test_get_started_layout_is_stable_before_and_after_navigation_enhancement(self):
        from playwright.sync_api import expect

        for width, height in ((412, 823), (1440, 900)):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": height})
                try:
                    page = context.new_page()
                    held = []
                    page.route("**/js/public_premium_navigation.js", lambda route: held.append(route))
                    page.goto(self.live_server_url + reverse("accounts:get-started"), wait_until="commit")
                    nav = page.locator("[data-lpp-navigation]")
                    heading = page.locator("#get-started-title")
                    expect(heading).to_be_visible()
                    page.wait_for_function("document.fonts.status === 'loaded'")
                    expect(nav).to_have_css("position", "fixed")
                    self.assertFalse(nav.evaluate("(el) => el.hasAttribute('data-lpp-enhanced')"))
                    content = nav.locator("#lpp-nav-content")
                    if width < 1280:
                        expect(content).to_be_hidden()
                        expect(nav.locator(".lpp-nav__toggle")).to_be_visible()
                    else:
                        expect(content).to_be_visible()
                    before = heading.bounding_box()
                    main = page.locator("#main-content")
                    main_before = main.bounding_box()
                    entry = page.locator(".lpp-entry")
                    expect(main).to_have_css("padding-top", "0px")
                    padding_before = entry.evaluate("(el) => getComputedStyle(el).paddingTop")
                    self.assertGreaterEqual(before["y"], nav.bounding_box()["height"])
                    self.assertEqual(len(held), 1)
                    held[0].continue_()
                    expect(nav).to_have_attribute("data-lpp-enhanced", "")
                    after = heading.bounding_box()
                    main_after = main.bounding_box()
                    self.assertAlmostEqual(before["y"], after["y"], delta=1)
                    self.assertAlmostEqual(main_before["y"], main_after["y"], delta=1)
                    expect(main).to_have_css("padding-top", "0px")
                    self.assertEqual(padding_before, entry.evaluate("(el) => getComputedStyle(el).paddingTop"))
                    closing = page.locator(".lumis-get-started__closing > img")
                    expect(closing).to_have_attribute("loading", "eager")
                    expect(closing).to_have_attribute("fetchpriority", "high")
                    if width < 1280:
                        nav.locator(".lpp-nav__toggle").click()
                        expect(content).to_be_visible()
                        nav.locator(".lpp-nav__toggle").press("Escape")
                        expect(content).to_be_hidden()
                finally:
                    context.close()

    def test_get_started_lean_css_and_responsive_image_preload(self):
        from playwright.sync_api import expect

        for width, height in ((412, 823), (1440, 900)):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": height})
                try:
                    page = context.new_page()
                    urls = []
                    page.on("request", lambda request: urls.append(request.url))
                    page.goto(self.live_server_url + reverse("accounts:get-started"))
                    expect(page.locator("#get-started-title")).to_be_visible()
                    expect(page.locator("#get-started-photographer .lpp-entry-card__action")).to_be_visible()
                    self.assertTrue(any("public_get_started.bundle.css" in url for url in urls), urls)
                    self.assertTrue(any("public_core.bundle.css" in url for url in urls), urls)
                    self.assertFalse(any("public_get_started.css" in url or "public_shell.bundle.css" in url
                                         for url in urls), urls)
                    preload = page.locator('link[rel="preload"][as="image"]')
                    expect(preload).to_have_count(1)
                    expect(preload).to_have_attribute("fetchpriority", "high")
                    self.assertFalse(preload.evaluate("(el) => el.hasAttribute('media')"))
                    image = page.locator(".lumis-get-started__closing > img")
                    expect(image).to_have_attribute("fetchpriority", "high")
                    if image.get_attribute("srcset"):
                        self.assertEqual(preload.get_attribute("imagesrcset"), image.get_attribute("srcset"))
                        self.assertEqual(preload.get_attribute("imagesizes"), image.get_attribute("sizes"))
                    else:
                        self.assertEqual(preload.get_attribute("href"), image.get_attribute("src"))
                    image.scroll_into_view_if_needed()
                    page.wait_for_function("document.querySelector('.lumis-get-started__closing > img').naturalWidth > 0")
                    self.assertEqual(len({url for url in urls if "destination-canyon-sunset" in url}), 1, urls)
                finally:
                    context.close()

    def test_get_started_native_menu_remains_usable_without_scripts(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 390, "height": 844},
                                           java_script_enabled=False)
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("accounts:get-started"))
            nav = page.locator("[data-lpp-navigation]")
            content = nav.locator("#lpp-nav-content")
            expect(content).to_be_hidden()
            nav.locator(".lpp-nav__toggle").click()
            expect(content).to_be_visible()
            nav.locator(".lpp-nav__toggle").click()
            expect(content).to_be_hidden()
            expect(page.locator("#get-started-photographer .lpp-entry-card__action")).to_be_visible()
        finally:
            context.close()

    def test_products_layout_is_stable_before_and_after_navigation_enhancement(self):
        from playwright.sync_api import expect

        for width, height in ((412, 823), (768, 1024), (1440, 900)):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": height})
                try:
                    page = context.new_page()
                    held = []
                    page.route("**/js/public_premium_navigation.js", lambda route: held.append(route))
                    page.goto(self.live_server_url + reverse("core:products"), wait_until="commit")
                    nav = page.locator("[data-lpp-navigation]")
                    heading = page.locator("[data-lpp-products] h1")
                    expect(heading).to_be_visible()
                    page.wait_for_function("document.fonts.status === 'loaded'")
                    expect(nav).to_have_css("position", "fixed")
                    self.assertFalse(nav.evaluate("(el) => el.hasAttribute('data-lpp-enhanced')"))
                    content = nav.locator("#lpp-nav-content")
                    if width < 1280:
                        expect(content).to_be_hidden()
                        expect(nav.locator(".lpp-nav__toggle")).to_be_visible()
                    else:
                        expect(content).to_be_visible()
                    before = heading.bounding_box()
                    main_before = page.locator("#main-content").bounding_box()
                    intro = page.locator(".lpp-products__intro")
                    padding_before = intro.evaluate("(el) => getComputedStyle(el).paddingTop")
                    self.assertEqual(len(held), 1)
                    held[0].continue_()
                    expect(nav).to_have_attribute("data-lpp-enhanced", "")
                    after = heading.bounding_box()
                    main_after = page.locator("#main-content").bounding_box()
                    self.assertAlmostEqual(before["y"], after["y"], delta=1)
                    self.assertAlmostEqual(main_before["y"], main_after["y"], delta=1)
                    self.assertEqual(padding_before, intro.evaluate("(el) => getComputedStyle(el).paddingTop"))
                    if width < 1280:
                        nav.locator(".lpp-nav__toggle").click()
                        expect(content).to_be_visible()
                        nav.locator(".lpp-nav__toggle").press("Escape")
                        expect(content).to_be_hidden()
                finally:
                    context.close()

    def test_products_native_menu_remains_usable_without_scripts(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 390, "height": 844},
                                           java_script_enabled=False)
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("core:products"))
            nav = page.locator("[data-lpp-navigation]")
            content = nav.locator("#lpp-nav-content")
            expect(content).to_be_hidden()
            nav.locator(".lpp-nav__toggle").click()
            expect(content).to_be_visible()
            nav.locator(".lpp-nav__toggle").click()
            expect(content).to_be_hidden()
            expect(page.locator("[data-lpp-products]").get_by_role("link", name="Start free", exact=True)).to_be_visible()
        finally:
            context.close()

    def test_products_overview_responsive_navigation_and_no_script(self):
        from playwright.sync_api import expect
        cases = ((1440, 900, True), (768, 1024, True), (390, 844, True), (320, 720, False))
        for width, height, scripts in cases:
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:products"))
                    root = page.locator("[data-lpp-products]")
                    expect(root.locator("h1")).to_have_count(1)
                    expect(root.locator("[data-product-card]")).to_have_count(6)
                    expect(page.locator("#preloader")).to_have_count(0)
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"))
                    start = root.get_by_role("link", name="Start free", exact=True)
                    expect(start).to_have_css("background-color", "rgb(208, 0, 0)")
                    card = root.locator('[data-product-card="galleries"]')
                    if scripts:
                        card.focus()
                        expect(card).to_be_focused()
                        card.press("Enter")
                    else:
                        card.click()
                    expect(page).to_have_url(self.live_server_url + reverse("galleries:client_galleries"))
                finally:
                    context.close()


    def test_photographer_workspace_marketing_responsive_and_no_script(self):
        from playwright.sync_api import expect
        for width, height, scripts in ((1440, 900, True), (768, 1024, True),
                                       (390, 844, True), (320, 720, False)):
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:for_photographers"))
                    root = page.locator("[data-lpp-workspace-marketing]")
                    expect(root.locator("h1")).to_have_count(1)
                    expect(root.locator("[data-workspace-feature]")).to_have_count(6)
                    expect(page.locator("#preloader")).to_have_count(0)
                    preview = root.locator("[data-workspace-dashboard-preview]")
                    expect(preview).to_be_visible()
                    expect(preview.locator("figcaption")).to_contain_text("Illustrative sample data")
                    expect(preview.locator("img")).to_have_count(0)
                    expect(preview.locator(".lpp-workspace-preview__metrics > div")).to_have_count(3)
                    expect(root.locator(".lpp-marketing-hero-art")).to_have_count(0)
                    expect(preview.locator(".lpp-workspace-preview__chart > span")).to_have_count(8)
                    self.assertTrue(preview.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    if width < 768:
                        expect(root.locator(".lpp-kicker")).to_be_visible()
                        hero = root.locator(".lpp-detail__hero")
                        actions = hero.locator(".lpp-actions")
                        self.assertGreaterEqual(preview.bounding_box()["y"], actions.bounding_box()["y"] + actions.bounding_box()["height"] - 1)
                        rail = root.locator(".lpp-detail__feature-grid")
                        cards = rail.locator("[data-workspace-feature]")
                        for card in cards.all():
                            description = card.locator("p").bounding_box()
                            action = card.locator(":scope > a, :scope > .lpp-detail__feature-links").bounding_box()
                            self.assertLessEqual(action["y"] - description["y"] - description["height"], 24)
                        closing = root.locator(".lpp-detail__closing-inner").bounding_box()
                        rail_box = rail.bounding_box()
                        self.assertLessEqual(closing["y"] - rail_box["y"] - rail_box["height"], 40)
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"))
                    start = root.locator("[data-photographer-action]")
                    expect(start).to_have_attribute("href", reverse("accounts:get-started"))
                    expect(start).to_have_css("background-color", "rgb(208, 0, 0)")
                    link = root.locator('[data-workspace-feature="bookings"]').get_by_role("link")
                    if scripts:
                        link.focus()
                        expect(link).to_be_focused()
                        link.press("Enter")
                    else:
                        link.click()
                    expect(page).to_have_url(self.live_server_url + reverse("core:business_hub_booking_calendar"))
                finally:
                    context.close()


    def test_client_galleries_marketing_responsive_demo_navigation(self):
        from playwright.sync_api import expect

        for width, height, scripts in ((1440, 900, True), (768, 1024, True),
                                       (390, 844, True), (320, 720, False)):
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    url = self.live_server_url + reverse("galleries:client_galleries")
                    page.goto(url)
                    root = page.locator("[data-lpp-gallery-marketing]")
                    expect(root.locator("h1")).to_have_count(1)
                    expect(root.locator("[data-gallery-design]")).to_have_count(4)
                    expect(root.locator("[data-gallery-feature]")).to_have_count(6)
                    expect(page.locator("#preloader")).to_have_count(0)
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"))
                    find = root.get_by_role("link", name="Find my photos", exact=True)
                    expect(find).to_have_css("background-color", "rgb(208, 0, 0)")
                    expect(find).to_have_attribute("href", reverse("accounts:find-photos-placeholder"))
                    for key in ("standard", "story", "masonry", "cinematic"):
                        card = root.locator(f'[data-gallery-design="{key}"]')
                        image = card.locator("img")
                        image.scroll_into_view_if_needed()
                        expect(image).to_have_js_property("complete", True)
                        self.assertGreater(image.evaluate("(img) => img.naturalWidth"), 0)
                    card = root.locator('[data-gallery-design="story"]')
                    if scripts:
                        card.focus()
                        expect(card).to_be_focused()
                        card.press("Enter")
                    else:
                        card.click()
                    expect(page).to_have_url(self.live_server_url + reverse("core:gallery_demo", args=["story"]) + "?from=client-galleries")
                    page.get_by_role("navigation", name="Explore other gallery designs").get_by_role("link", name="Cinematic", exact=True).click()
                    expect(page).to_have_url(self.live_server_url + reverse("core:gallery_demo", args=["cinematic"]) + "?from=client-galleries")
                    page.get_by_role("link", name="Back to gallery designs").click()
                    expect(page).to_have_url(url + "#gallery-designs")
                    expect(root.locator("[data-gallery-design]")).to_have_count(4)
                finally:
                    context.close()


    def test_ai_marketing_pages_responsive_static_examples(self):
        from playwright.sync_api import expect

        for width, height, scripts in ((1440, 900, True), (768, 1024, True),
                                       (390, 844, True), (320, 720, False)):
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": height},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("ai_engine:photo_search"))
                    root = page.locator("[data-lpp-ai-marketing]")
                    for count in (4, 2):
                        expect(root.locator("h1")).to_have_count(1)
                        expect(root.locator("[data-ai-capability]")).to_have_count(count)
                        expect(root.locator("[data-ai-readiness]")).to_have_count(count)
                        expect(page.locator("#preloader")).to_have_count(0)
                        expect(root.locator('input[type="file"]')).to_have_count(0)
                        self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"))
                        for image in root.locator(".lpp-ai-marketing__example img").all():
                            image.scroll_into_view_if_needed()
                            expect(image).to_have_js_property("complete", True)
                            self.assertGreater(image.evaluate("(img) => img.naturalWidth"), 0)
                        if count == 4:
                            find = root.get_by_role("link", name="Find my photos", exact=True)
                            expect(find).to_have_css("background-color", "rgb(208, 0, 0)")
                            expect(find).to_have_attribute("href", reverse("accounts:find-photos-placeholder"))
                            link = root.get_by_role("link", name="Explore editing and culling workflows")
                            if scripts:
                                link.focus()
                                expect(link).to_be_focused()
                                link.press("Enter")
                            else:
                                link.click()
                            expect(page).to_have_url(self.live_server_url + reverse("ai_engine:editing_culling"))
                        else:
                            root.get_by_role("link", name="All AI photo tools").click()
                            expect(page).to_have_url(self.live_server_url + reverse("ai_engine:photo_search"))
                finally:
                    context.close()


    def test_website_marketing_theme_navigation(self):
        from playwright.sync_api import expect
        for width, scripts in ((1440, True), (390, True), (320, False)):
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": 844},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    url = self.live_server_url + reverse("photographers:websites")
                    page.goto(url)
                    root = page.locator("[data-lpp-websites-marketing]")
                    expect(root.locator("h1")).to_have_count(1)
                    expect(root.locator("[data-website-theme]")).to_have_count(6)
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    card = root.locator('[data-website-theme="frame"]')
                    image = card.locator("img")
                    image.scroll_into_view_if_needed()
                    expect(image).to_have_js_property("complete", True)
                    self.assertGreater(image.evaluate("(img) => img.naturalWidth"), 0)
                    if scripts:
                        card.focus()
                        card.press("Enter")
                    else:
                        card.click()
                    expect(page).to_have_url(self.live_server_url + reverse("photographers:public-theme-demo", args=["frame"]))
                    expect(page.locator("[data-public-theme-demo]")).to_be_visible()
                    expect(page.locator('input[name="website_theme"]')).to_have_count(0)
                    page.get_by_role("link", name="Back to website themes").click()
                    expect(page).to_have_url(url + "#website-themes")
                finally:
                    context.close()

    def test_all_website_theme_mobile_layouts_and_navigation(self):
        from playwright.sync_api import expect
        from apps.photographers.themes import THEME_DEFINITIONS

        for width in (320, 375, 390, 430, 768, 1440):
            context = self.browser.new_context(
                viewport={"width": width, "height": 844}, reduced_motion="reduce")
            try:
                page = context.new_page()
                for definition in THEME_DEFINITIONS.values():
                    with self.subTest(width=width, theme=definition["slug"]):
                        page.goto(self.live_server_url + reverse(
                            "photographers:public-theme-demo", args=[definition["slug"]]))
                        expect(page.locator("h1")).to_have_count(1)
                        self.assertTrue(page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth + 1"))
                        menu = page.locator(".lumis-showcase-mobile-menu")
                        summary = menu.locator("summary")
                        if width <= 900:
                            expect(summary).to_be_visible()
                            expect(menu.locator("nav")).to_be_hidden()
                            summary.focus()
                            summary.press("Enter")
                            expect(menu.get_by_role("link", name="Contact", exact=True)).to_be_visible()
                            summary.press("Escape")
                            expect(menu.locator("nav")).to_be_hidden()
                            expect(summary).to_be_focused()
                        else:
                            expect(menu).to_be_hidden()
                            expect(page.locator(".lumis-showcase-desktop-nav")).to_be_visible()
                        if width <= 600:
                            image = page.locator(".showcase-hero img").first
                            expect(image).to_have_css("object-fit", "contain")
                            copy = page.locator(".showcase-hero__content").bounding_box()
                            picture = image.bounding_box()
                            self.assertGreaterEqual(copy["y"] + 1, picture["y"] + picture["height"])
                            expect(page.locator(".showcase-hero__content > a")).to_be_visible()
                            toolbar = page.locator("[data-public-theme-demo]")
                            title = toolbar.locator(".showcase-sample-mobile")
                            back = toolbar.get_by_role("link", name="Back to website themes")
                            badge = toolbar.locator(".showcase-demo-badge")
                            expect(title).to_have_text(definition["name"])
                            expect(title).to_be_visible()
                            expect(toolbar.locator(".showcase-sample-desktop")).to_be_hidden()
                            expect(toolbar.locator(".showcase-demo-desktop-label")).to_be_hidden()
                            expect(back.locator("span:visible")).to_have_text("Themes")
                            expect(back).to_have_attribute("href", reverse("photographers:websites") + "#website-themes")
                            expect(badge).to_have_text("Demo")
                            expect(badge).to_be_visible()
                            expect(toolbar).to_have_css("display", "grid")
                            expect(toolbar).to_have_css("position", "relative")
                            expect(toolbar).to_have_css("align-items", "center")
                            # Read one layout snapshot. Independent bounding_box calls can
                            # straddle scroll anchoring or lazy-media layout updates.
                            bounds, left, middle, right = toolbar.evaluate("""el => {
                                const rect = node => {
                                    const {x, y, width, height} = node.getBoundingClientRect();
                                    return {x, y, width, height};
                                };
                                return [el, el.querySelector('.showcase-demo-back'),
                                    el.querySelector('.showcase-sample-mobile'),
                                    el.querySelector('.showcase-demo-badge')].map(rect);
                            }""")
                            self.assertGreaterEqual(left["height"], 44)
                            self.assertAlmostEqual(middle["x"] + middle["width"] / 2,
                                                   bounds["x"] + bounds["width"] / 2, delta=1)
                            for item in (left, middle, right):
                                self.assertAlmostEqual(item["y"] + item["height"] / 2,
                                                       bounds["y"] + (bounds["height"] - 1) / 2, delta=1)
                            self.assertLessEqual(left["x"] + left["width"], middle["x"])
                            self.assertLessEqual(middle["x"] + middle["width"], right["x"])
                            self.assertGreaterEqual(bounds["height"], 56)
                            self.assertLessEqual(bounds["height"], 58)
                            back.focus()
                            expect(back).to_be_focused()
                            expect(page.locator(".showcase-hero__content > span")).to_be_hidden()
                            expect(page.locator(".showcase-hero__content > p")).to_be_hidden()
                            for card in page.locator(".showcase-service-card").all():
                                self.assertLess(card.bounding_box()["height"], 120)
                                details = card.locator(".showcase-service-mobile-details")
                                expect(details.locator("summary")).to_be_visible()
                                expect(details.locator("p")).to_be_hidden()
                                details.locator("summary").press("Enter")
                                expect(details.locator("p")).to_be_visible()
                                details.locator("summary").click()
                                expect(details.locator("p")).to_be_hidden()
                            for video in page.locator(".showcase-films__media video").all():
                                bounds = video.bounding_box()
                                self.assertAlmostEqual(bounds["height"], bounds["width"] * 9 / 16, delta=2)
                            for stats in page.locator(".showcase-stats dl").all():
                                metrics = stats.locator("div").all()
                                if len(metrics) == 3:
                                    ys = [metric.bounding_box()["y"] for metric in metrics]
                                    self.assertLessEqual(max(ys) - min(ys), 1)
                            for carousel in page.locator("[data-review-carousel]").all():
                                expect(carousel.locator("[data-review-slide]:visible")).to_have_count(1)
                                carousel.locator("[data-review-next]").click()
                                expect(carousel.locator("[data-review-slide]:visible")).to_have_count(1)
                        else:
                            expect(page.locator(".showcase-sample-mobile")).to_be_hidden()
                            expect(page.locator(".showcase-sample-desktop")).to_be_visible()
                            expect(page.locator(".showcase-demo-badge")).to_be_hidden()
                            expect(page.locator(".showcase-demo-desktop-label")).to_be_visible()
                            expect(page.locator(".showcase-hero__content > p")).to_be_visible()
                            for details in page.locator(".showcase-service-mobile-details").all():
                                expect(details).to_be_hidden()
                            for copy in page.locator(".showcase-service-desktop-copy").all():
                                expect(copy.locator("p")).to_be_visible()
                        # Exercise anchor navigation after layout assertions so the
                        # non-sticky toolbar is measured before leaving the top of the page.
                        if width <= 900:
                            summary.click()
                            menu.get_by_role("link", name="Contact", exact=True).click()
                            expect(menu.locator("nav")).to_be_hidden()
                            expect(page).to_have_url(self.live_server_url + reverse(
                                "photographers:public-theme-demo", args=[definition["slug"]]) + "#contact")
            finally:
                context.close()

    def test_mobile_theme_navigation_without_javascript(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 320, "height": 720},
                                           java_script_enabled=False)
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("photographers:public-theme-demo", args=["frame"]))
            menu = page.locator(".lumis-showcase-mobile-menu")
            menu.locator("summary").click()
            expect(menu.get_by_role("link", name="Contact", exact=True)).to_be_visible()
            menu.get_by_role("link", name="Contact", exact=True).click()
            expect(page).to_have_url(self.live_server_url + reverse(
                "photographers:public-theme-demo", args=["frame"]) + "#contact")
        finally:
            context.close()

    def test_mobile_service_disclosures_work_without_javascript(self):
        from playwright.sync_api import expect
        context = self.browser.new_context(viewport={"width": 320, "height": 720},
                                           java_script_enabled=False)
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse(
                "photographers:public-theme-demo", args=["narrative"]))
            details = page.locator(".showcase-service-mobile-details").first
            expect(details.locator("p")).to_be_hidden()
            details.locator("summary").click()
            expect(details.locator("p")).to_be_visible()
            details.locator("summary").press("Enter")
            expect(details.locator("p")).to_be_hidden()
        finally:
            context.close()

    def test_client_marketing_and_access_guide_responsive(self):
        from playwright.sync_api import expect
        for width, scripts in ((1440, True), (390, True), (320, False)):
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": 844},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("clients:for_clients"))
                    root = page.locator("[data-lpp-client-marketing]")
                    expect(root.locator("[data-client-step]")).to_have_count(3)
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    action = root.get_by_role("link", name="Find my photos", exact=True).first
                    expect(action).to_have_css("background-color", "rgb(208, 0, 0)")
                    action.click()
                    expect(page).to_have_url(self.live_server_url + reverse("accounts:find-photos-placeholder"))
                    expect(page.locator("[data-lpp-photo-access-marketing]")).to_be_visible()
                    expect(page.locator("#preloader")).to_have_count(0)
                finally:
                    context.close()

    def test_marketplace_marketing_responsive_preview(self):
        from playwright.sync_api import expect
        for width, scripts in ((1440, True), (390, True), (320, False)):
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": 844},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("marketplace:find_photographer"))
                    root = page.locator("[data-lpp-marketplace-marketing]")
                    expect(root.locator("[data-marketplace-style]")).to_have_count(3)
                    expect(root.locator(".lpp-collection__notice")).to_contain_text("Marketplace preview")
                    self.assertTrue(root.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                    expect(root.get_by_role("button")).to_have_count(0)
                    root.get_by_role("link", name="Explore photographer tools").click()
                    expect(page).to_have_url(self.live_server_url + reverse("core:for_photographers"))
                finally:
                    context.close()


    def test_product_marketing_mobile_swipe_rails_and_side_by_side_actions(self):
        from playwright.sync_api import expect
        routes = (
            "core:products", "core:for_photographers", "galleries:client_galleries",
            "ai_engine:photo_search", "ai_engine:editing_culling", "photographers:websites",
            "clients:for_clients", "marketplace:find_photographer", "accounts:find-photos-placeholder",
        )
        for width, scripts in ((390, True), (320, False), (1440, True)):
            with self.subTest(width=width, scripts=scripts):
                context = self.browser.new_context(viewport={"width": width, "height": 844},
                                                   reduced_motion="reduce", java_script_enabled=scripts)
                try:
                    page = context.new_page()
                    for route in routes:
                        with self.subTest(route=route):
                            page.goto(self.live_server_url + reverse(route))
                            root = page.locator(".lpp-products, .lpp-detail")
                            mobile = width < 768
                            heading = root.locator("h1")
                            expect(heading.locator(".lpp-marketing-mobile-copy")).to_be_visible() if mobile else expect(heading.locator(".lpp-marketing-mobile-copy")).to_be_hidden()
                            expect(heading.locator(".lpp-marketing-desktop-copy")).to_be_hidden() if mobile else expect(heading.locator(".lpp-marketing-desktop-copy")).to_be_visible()
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"))
                            rails = root.locator(".lpp-marketing-rail")
                            self.assertGreater(rails.count(), 0)
                            for rail in rails.all():
                                expect(rail).to_have_attribute("tabindex", "0")
                                if mobile:
                                    expect(rail).to_have_css("overflow-x", "auto")
                                    self.assertTrue(rail.evaluate("(el) => el.scrollWidth > el.clientWidth"))
                                    rail.focus()
                                    expect(rail).to_be_focused()
                                    rail.evaluate("(el) => { el.scrollLeft = el.scrollWidth; }")
                                    self.assertGreater(rail.evaluate("(el) => el.scrollLeft"), 0)
                                else:
                                    self.assertTrue(rail.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1"))
                            actions = root.locator(".lpp-actions").first
                            buttons = actions.locator("a:visible")
                            if mobile and buttons.count() == 2:
                                first, second = buttons.nth(0).bounding_box(), buttons.nth(1).bounding_box()
                                self.assertAlmostEqual(first["y"], second["y"], delta=2)
                                self.assertGreaterEqual(first["height"], 44)
                                self.assertGreaterEqual(second["height"], 44)
                            footer_phrase = page.locator(".lpp-footer__brand > p")
                            if mobile:
                                expect(footer_phrase).to_be_visible()
                                expect(footer_phrase).to_have_text("Photography, connected.")
                                footer = page.locator("[data-lpp-footer]")
                                expect(footer.get_by_role("navigation", name="Essential footer navigation", exact=True)).to_be_visible()
                                expect(footer.get_by_role("navigation", name="Essential footer navigation", exact=True).get_by_role("link")).to_have_count(8)
                                expect(footer.get_by_role("navigation", name="Footer navigation", exact=True, include_hidden=True)).to_be_hidden()
                                expect(footer.locator(".lpp-footer__learn")).to_be_hidden()
                                expect(root.locator(".lpp-copy").first).to_be_visible()
                                expect(root.locator(".lpp-copy").first.locator(".lpp-marketing-mobile-copy")).to_be_visible()
                                expect(root.locator(".lpp-copy").first.locator(".lpp-marketing-desktop-copy")).to_be_hidden()
                                if route.startswith("ai_engine:"):
                                    expect(root.locator(".lpp-ai-marketing__notice")).to_be_visible()
                                if route.startswith("marketplace:"):
                                    expect(root.locator(".lpp-collection__notice")).to_be_visible()
                            else:
                                expect(footer_phrase).to_be_visible()
                finally:
                    context.close()

    def test_mobile_marketing_card_copy_is_shorter_and_desktop_copy_is_preserved(self):
        from playwright.sync_api import expect
        for width in (390, 1440):
            context = self.browser.new_context(viewport={"width": width, "height": 844},
                                               reduced_motion="reduce")
            try:
                page = context.new_page()
                for route in ("core:products", "core:for_photographers", "galleries:client_galleries",
                              "ai_engine:photo_search", "ai_engine:editing_culling", "photographers:websites",
                              "clients:for_clients", "marketplace:find_photographer", "accounts:find-photos-placeholder"):
                    with self.subTest(width=width, route=route):
                        page.goto(self.live_server_url + reverse(route))
                        copy = page.locator(".lpp-marketing-rail p:has(> .lpp-marketing-mobile-copy)").first
                        short = copy.locator(".lpp-marketing-mobile-copy")
                        long = copy.locator(".lpp-marketing-desktop-copy")
                        self.assertLess(len(short.text_content()), len(long.text_content()))
                        if width < 768:
                            expect(short).to_be_visible()
                            expect(long).to_be_hidden()
                        else:
                            expect(long).to_be_visible()
                            expect(short).to_be_hidden()
            finally:
                context.close()


    def test_editorial_mobile_heroes_and_option_b_cards(self):
        from playwright.sync_api import expect

        routes = (
            ("core:products", "products", None),  # MP7.6.2 uses a light gradient at every width.
            ("core:for_photographers", "photographer-workspace", "rgb(232, 235, 227)"),
            ("galleries:client_galleries", "client-galleries", "rgb(238, 226, 214)"),
            ("ai_engine:photo_search", "ai-photo-tools", "rgb(234, 229, 241)"),
            ("ai_engine:editing_culling", "ai-photo-tools", "rgb(234, 229, 241)"),
            ("photographers:websites", "photographer-websites", "rgb(227, 233, 238)"),
            ("clients:for_clients", "client-experience", "rgb(241, 226, 225)"),
            ("marketplace:find_photographer", "marketplace", "rgb(225, 235, 229)"),
            ("accounts:find-photos-placeholder", "client-experience", "rgb(241, 226, 225)"),
        )
        for width, scripts in ((320, False), (390, True), (1440, True)):
            context = self.browser.new_context(viewport={"width": width, "height": 844},
                                               reduced_motion="reduce", java_script_enabled=scripts)
            try:
                page = context.new_page()
                for route, theme, color in routes:
                    with self.subTest(width=width, route=route):
                        page.goto(self.live_server_url + reverse(route))
                        hero = page.locator(f'[data-marketing-hero="{theme}"]')
                        expect(hero).to_have_count(1)
                        expect(hero.locator(".lpp-marketing-hero-art")).to_have_count(0)
                        if route == "core:products":
                            # The separately approved Products hero uses gradients,
                            # not the shared solid-color editorial hero.
                            expect(hero).to_have_attribute("data-lpp-theme", "light")
                            gradient = hero.evaluate("(el) => getComputedStyle(el).backgroundImage")
                            self.assertIn("radial-gradient(", gradient)
                            self.assertIn("linear-gradient(", gradient)
                            for stop in ("rgb(239, 208, 181)", "rgb(252, 247, 239)",
                                         "rgb(248, 238, 227)", "rgb(235, 216, 197)"):
                                self.assertIn(stop, gradient)
                            expect(hero.locator("h1")).to_have_css("color", "rgb(33, 29, 26)")
                            platform = hero.locator(".lpp-products__platform")
                            expect(platform).to_be_visible()
                            expect(platform.get_by_role("heading", name="6 core tools", exact=True)).to_be_visible()
                            camera = platform.locator(".lpp-products__platform-camera")
                            expect(camera).to_be_visible()
                            expect(camera).to_have_js_property("complete", True)
                            self.assertGreater(camera.evaluate("(img) => img.naturalWidth"), 0)
                            tools = platform.locator("[data-platform-tool]")
                            expect(tools).to_have_count(6)
                            for key, target in (
                                ("workspace", "core:for_photographers"),
                                ("galleries", "galleries:client_galleries"),
                                ("ai", "ai_engine:photo_search"),
                                ("websites", "photographers:websites"),
                                ("clients", "clients:for_clients"),
                                ("marketplace", "marketplace:find_photographer"),
                            ):
                                expect(platform.locator(f'[data-platform-tool="{key}"]')).to_have_attribute(
                                    "href", reverse(target))
                            toggle = platform.locator("[data-marketing-toggle]")
                            if width < 768 and scripts:
                                expect(toggle).to_be_visible()
                                expect(toggle).to_have_attribute("aria-expanded", "false")
                                expect(platform.locator("[data-platform-tool]:visible")).to_have_count(3)
                                expect(toggle).to_contain_text("View 3 more")
                                toggle.focus()
                                expect(toggle).to_be_focused()
                                toggle.press("Enter")
                                expect(toggle).to_have_attribute("aria-expanded", "true")
                                expect(toggle).to_contain_text("Show less")
                                expect(platform.locator("[data-platform-tool]:visible")).to_have_count(6)
                                toggle.click()
                                expect(toggle).to_have_attribute("aria-expanded", "false")
                                expect(platform.locator("[data-platform-tool]:visible")).to_have_count(3)
                            else:
                                expect(toggle).to_be_hidden()
                                expect(platform.locator("[data-platform-tool]:visible")).to_have_count(6)
                            expect(platform.locator(".lpp-products__platform-note")).to_contain_text(
                                "AI tools in development")
                            expect(platform.locator(".lpp-products__platform-note")).to_contain_text(
                                "Marketplace preview")
                            expect(hero.get_by_role("link", name="Start free", exact=True)).to_have_attribute(
                                "href", reverse("accounts:get-started"))
                            expect(hero.get_by_role("link", name="View pricing", exact=True)).to_have_attribute(
                                "href", reverse("core:pricing"))
                        if width < 768:
                            if route != "core:products":
                                expect(hero).to_have_css("background-color", color)
                            expect(hero.locator("h1")).to_have_css("color", "rgb(33, 29, 26)")
                            expect(hero.locator(".lpp-kicker")).to_be_visible()
                            expect(hero.locator(".lpp-kicker .lpp-marketing-mobile-copy")).to_be_visible()
                            expect(hero.locator(".lpp-kicker .lpp-marketing-desktop-copy")).to_be_hidden()
                            root = page.locator(".lpp-products, .lpp-detail")
                            for rail in root.locator(".lpp-marketing-rail").all():
                                expect(rail).to_have_css("align-items", "start")
                                expect(rail).to_have_css("overflow-x", "auto")
                            if route == "photographers:websites":
                                theme_rail = root.locator(".lpp-collection__grid.lpp-marketing-rail")
                                expect(theme_rail).to_have_css("scroll-snap-type", "x mandatory")
                                for theme_card in theme_rail.locator(".lpp-collection__card").all():
                                    expect(theme_card).to_have_css("scroll-snap-align", "start")
                            for card in root.locator(".lpp-marketing-rail :is(.lpp-detail__feature,.lpp-products__card)").all():
                                expect(card).to_have_css("align-self", "start")
                                actions = card.locator(":scope > a, :scope > .lpp-detail__feature-links, :scope > .lpp-products__card-action")
                                if actions.count():
                                    description = card.locator("p").bounding_box()
                                    action = actions.first.bounding_box()
                                    self.assertLessEqual(action["y"] - description["y"] - description["height"], 24)
                            closing = root.locator(".lpp-detail__closing, .lpp-products__closing")
                            expect(closing).to_have_css("padding-top", "0px")
                        else:
                            if route != "core:products":
                                expect(hero).to_have_css("background-color", "rgb(20, 19, 19)")
                            expect(hero.locator(".lpp-kicker .lpp-marketing-desktop-copy")).to_be_visible()
                            expect(hero.locator(".lpp-kicker .lpp-marketing-mobile-copy")).to_be_hidden()
                        if route == "core:for_photographers":
                            expect(hero.locator("[data-workspace-dashboard-preview]")).to_be_visible()
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"))
                        if route == "core:products":
                            cards = page.locator("[data-product-card]")
                            expect(cards).to_have_count(6)
                            expect(cards.locator("img")).to_have_count(0)
                            colors = (
                                "rgb(232, 235, 227)", "rgb(238, 226, 214)",
                                "rgb(234, 229, 241)", "rgb(225, 235, 229)",
                                "rgb(227, 233, 238)", "rgb(241, 226, 225)",
                            )
                            for index, card in enumerate(cards.all()):
                                number = card.locator(".lpp-marketing-feature-number")
                                expect(number).to_have_text(f"{index + 1:02d}")
                                expect(card.locator(".lpp-products__icon")).to_be_visible()
                                if width < 768:
                                    expect(number).to_be_visible()
                                    expect(card).to_have_css("background-color", colors[index])
                                    self.assertIn("editorial-contours", card.evaluate(
                                        "(el) => getComputedStyle(el).backgroundImage"
                                    ))
                                else:
                                    expect(number).to_be_hidden()
                                    expect(card).to_have_css("background-color", "rgb(255, 255, 255)")
                            expect(cards.locator(".lpp-products__status")).to_have_text(
                                ["In development", "Preview"]
                            )
                        features = page.locator(".lpp-marketing-rail .lpp-detail__feature")
                        if features.count():
                            number = features.first.locator(".lpp-marketing-feature-number")
                            if width < 768:
                                expect(number).to_be_visible()
                                expect(features.first).to_have_css("background-color", "rgb(232, 235, 227)")
                            else:
                                expect(number).to_be_hidden()
                                expect(features.first).to_have_css("background-color", "rgb(255, 255, 255)")
            finally:
                context.close()

    def test_shared_shell_icon_fast_path_and_batched_mutations(self):
        from playwright.sync_api import expect

        context = self.browser.new_context(viewport={"width": 412, "height": 823})
        try:
            page = context.new_page()
            requests, errors = [], []
            page.on("request", lambda request: requests.append(request.url))
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script("""(() => {
                window.iconProbe = {cssRules: 0, subtreeScans: 0, pseudoReads: 0};
                const descriptor = Object.getOwnPropertyDescriptor(CSSStyleSheet.prototype, 'cssRules');
                Object.defineProperty(CSSStyleSheet.prototype, 'cssRules', {
                    ...descriptor,
                    get() {
                        if (this.ownerNode?.matches?.('link[data-public-icons]')) window.iconProbe.cssRules++;
                        return descriptor.get.call(this);
                    }
                });
                const query = Element.prototype.querySelectorAll;
                Element.prototype.querySelectorAll = function(selector) {
                    // The independent app-alert observer queries this same
                    // inserted node too. Count only the icon controller's scan.
                    if (this.id === 'icon-fast-path-parent' && selector === '[class*="bi-"]') window.iconProbe.subtreeScans++;
                    return query.call(this, selector);
                };
                const computed = window.getComputedStyle;
                window.getComputedStyle = function(el, pseudo) {
                    if (pseudo === '::before' && el.id === 'icon-fast-path-parent') window.iconProbe.pseudoReads++;
                    return computed.call(this, el, pseudo);
                };
            })();""")
            for route in ("core:index", "core:pricing", "accounts:get-started"):
                with self.subTest(route=route):
                    requests.clear()
                    page.goto(self.live_server_url + reverse(route))
                    expect(page.locator("[data-lpp-navigation]")).to_have_attribute("data-lpp-enhanced", "")
                    page.evaluate("""async () => {
                        const parent = document.createElement('i');
                        parent.id = 'icon-fast-path-parent';
                        parent.className = 'bi bi-check2';
                        document.body.append(parent);
                        const child = document.createElement('span');
                        child.className = 'bi bi-arrow-right';
                        parent.append(child);
                        // Parent and child insertion records are handled once.
                        await new Promise(requestAnimationFrame);
                        parent.classList.add('test-state');
                        parent.classList.remove('test-state');
                        parent.classList.replace('bi-check2', 'bi-heart');
                        await new Promise(requestAnimationFrame);
                        await new Promise(requestAnimationFrame);
                    }""")
                    self.assertEqual(page.evaluate("window.iconProbe"), {
                        "cssRules": 0, "subtreeScans": 1, "pseudoReads": 0,
                    })
                    self.assertFalse(any("bootstrap-icons.css" in url for url in requests), requests)
                    expect(page.locator("html")).not_to_have_attribute("data-lpp-icon-fallback", "")
                    # Nested additions must still find a previously unsupported glyph.
                    page.evaluate("""() => {
                        const wrapper = document.createElement('span');
                        document.querySelector('#icon-fast-path-parent').after(wrapper);
                        const icon = document.createElement('i');
                        icon.className = 'bi bi-alarm';
                        wrapper.append(icon);
                    }""")
                    expect(page.locator("html")).to_have_attribute("data-lpp-icon-fallback", "")
                    self.assertEqual(sum("bootstrap-icons.css" in url for url in requests), 1, requests)
                    self.assertFalse(page.locator("link[data-public-icons]").evaluate("(el) => el.disabled"))
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_rendering_hero_releases_animation_and_icon_fallback_remains_dynamic(self):
        from playwright.sync_api import expect

        context = self.browser.new_context(viewport={"width": 1440, "height": 900},
                                           reduced_motion="no-preference")
        try:
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.live_server_url + reverse("core:index"))
            hero = page.locator("[data-lpp-hero]")
            hero.locator("[data-lpp-next]").click()
            expect(hero.locator("[data-lpp-entering]")).to_have_count(0)
            page.emulate_media(reduced_motion="reduce")
            hero.locator("[data-lpp-next]").click()
            expect(hero.locator("[data-lpp-entering]")).to_have_count(0)
            page.evaluate("""() => {
                const icon = document.createElement("i");
                icon.id = "performance-icon-probe";
                icon.className = "bi bi-check2";
                document.body.append(icon);
                icon.classList.add("test-state");
            }""")
            expect(page.locator("#performance-icon-probe")).to_be_attached()
            self.assertFalse(page.locator("html").evaluate("(el) => el.hasAttribute('data-lpp-icon-fallback')"))
            page.evaluate("""() => {
                document.querySelector("#performance-icon-probe").className = "bi bi-alarm";
            }""")
            expect(page.locator("html")).to_have_attribute("data-lpp-icon-fallback", "")
            self.assertFalse(page.locator("link[data-public-icons]").evaluate("(el) => el.disabled"))
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_login_carousel_autoplay_respects_motion_and_focus(self):
        from playwright.sync_api import expect

        context = self.browser.new_context(viewport={"width": 1440, "height": 900},
                                           reduced_motion="reduce")
        try:
            page = context.new_page()
            page.goto(self.live_server_url + reverse("accounts:login"))
            carousel = page.locator("[data-login-carousel]")
            expect(carousel.locator(".swiper-slide-active")).to_be_visible()
            page.mouse.move(0, 0)
            carousel.scroll_into_view_if_needed()
            page.wait_for_function("!document.querySelector('[data-login-carousel]').swiper.autoplay.running")
            page.emulate_media(reduced_motion="no-preference")
            page.wait_for_function("document.querySelector('[data-login-carousel]').swiper.autoplay.running")
            carousel.locator(".swiper-button-next").focus()
            page.wait_for_function("!document.querySelector('[data-login-carousel]').swiper.autoplay.running")
            page.emulate_media(reduced_motion="reduce")
            page.locator("#main-content").focus()
            self.assertFalse(carousel.evaluate("(el) => el.swiper.autoplay.running"))
            page.set_viewport_size({"width": 390, "height": 844})
            expect(carousel).to_be_hidden()
            self.assertFalse(carousel.evaluate("(el) => el.swiper.autoplay.running"))
        finally:
            context.close()

    def test_homepage_desktop_modules_are_requested_only_at_desktop_breakpoint(self):
        from playwright.sync_api import expect

        context = self.browser.new_context(viewport={"width": 390, "height": 844},
                                           reduced_motion="reduce")
        try:
            page = context.new_page()
            scripts, css_requests, errors = [], [], []
            page.on("request", lambda request: css_requests.append(request.url)
                    if "public_home_" in request.url and ".bundle.css" in request.url else None)
            page.on("request", lambda request: scripts.append(request.url)
                    if request.resource_type == "script" else None)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.live_server_url + reverse("core:index"))
            expect(page.locator("[data-lpp-hero-controls]").first).to_be_visible()
            expect(page.locator("[data-pricing-toggle]")).to_be_visible()
            modules = ("public_platform_showcase.js", "public_intelligence.js",
                       "public_workflow_story.js", "public_marketplace_experience.js")
            self.assertFalse(any(name in url for name in modules for url in scripts), scripts)
            mobile_css = page.locator('link[data-home-css="mobile"]')
            desktop_css = page.locator('link[data-home-css="desktop"]')
            expect(mobile_css).to_have_attribute("media", "all")
            expect(desktop_css).to_have_count(0)
            self.assertEqual(sum("public_home_mobile.bundle.css" in url for url in css_requests), 1, css_requests)
            self.assertFalse(any("public_home_desktop.bundle.css" in url for url in css_requests), css_requests)
            page.set_viewport_size({"width": 1440, "height": 900})
            expect(desktop_css).to_have_attribute("media", "all")
            expect(mobile_css).to_have_attribute("media", "not all")
            expect(page.locator("[data-lpp-showcase-tabs]")).to_be_visible()
            expect(page.locator("[data-intel-tabs]")).to_be_visible()
            expect(page.locator("[data-journey-controls]").first).to_be_visible()
            expect(page.locator("[data-market-filters]")).to_be_visible()
            for name in modules:
                self.assertEqual(sum(name in url for url in scripts), 1, scripts)
            page.set_viewport_size({"width": 390, "height": 844})
            expect(mobile_css).to_have_attribute("media", "all")
            expect(desktop_css).to_have_attribute("media", "not all")
            expect(page.locator("[data-lpp-intelligence]")).to_be_hidden()
            page.set_viewport_size({"width": 1440, "height": 900})
            expect(desktop_css).to_have_attribute("media", "all")
            expect(mobile_css).to_have_attribute("media", "not all")
            expect(page.locator("[data-intel-tabs]")).to_be_visible()
            self.assertEqual(sum("public_home_desktop.bundle.css" in url for url in css_requests), 1, css_requests)
            self.assertEqual(sum("public_home_mobile.bundle.css" in url for url in css_requests), 1, css_requests)
            for name in modules:
                self.assertEqual(sum(name in url for url in scripts), 1, scripts)
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_homepage_desktop_initial_css_and_resize_to_mobile(self):
        from playwright.sync_api import expect

        context = self.browser.new_context(viewport={"width": 1440, "height": 900},
                                           reduced_motion="reduce")
        try:
            page = context.new_page()
            css_requests = []
            page.on("request", lambda request: css_requests.append(request.url)
                    if "public_home_" in request.url and ".bundle.css" in request.url else None)
            page.goto(self.live_server_url + reverse("core:index"))
            desktop = page.locator('link[data-home-css="desktop"]')
            mobile = page.locator('link[data-home-css="mobile"]')
            expect(desktop).to_have_attribute("media", "all")
            expect(mobile).to_have_count(0)
            self.assertFalse(any("public_home_mobile.bundle.css" in url for url in css_requests), css_requests)
            self.assertEqual(sum("public_home_desktop.bundle.css" in url for url in css_requests), 1, css_requests)
            expect(page.locator("[data-lpp-intelligence]")).to_be_visible()

            held = []
            page.route("**/css/public_home_mobile.bundle.css", lambda route: held.append(route))
            page.set_viewport_size({"width": 390, "height": 844})
            expect(mobile).to_have_count(1)
            expect(desktop).to_have_attribute("media", "all")
            expect(mobile).to_have_attribute("media", "not all")
            expect(page.locator("[data-pricing-toggle]")).to_be_visible()
            # Wait for the intercepted request, not a fixed delay.
            page.wait_for_function("""() => document.querySelector('[data-home-css="mobile"]') !== null""")
            # Playwright delivers the route callback during browser RPCs.
            for _ in range(20):
                if held:
                    break
                page.evaluate("() => new Promise(requestAnimationFrame)")
            self.assertEqual(len(held), 1)
            held[0].continue_()
            expect(mobile).to_have_attribute("media", "all")
            expect(desktop).to_have_attribute("media", "not all")
            expect(page.locator(".lpm-simple-home")).to_be_visible()
            expect(page.locator("[data-lpp-intelligence]")).to_be_hidden()
            page.set_viewport_size({"width": 1440, "height": 900})
            expect(desktop).to_have_attribute("media", "all")
            expect(mobile).to_have_attribute("media", "not all")
            self.assertEqual(sum("public_home_mobile.bundle.css" in url for url in css_requests), 1, css_requests)
        finally:
            context.close()

    def test_homepage_css_noscript_fallback_both_viewports(self):
        from playwright.sync_api import expect

        for width in (390, 1440):
            with self.subTest(width=width):
                context = self.browser.new_context(viewport={"width": width, "height": 900},
                                                   java_script_enabled=False)
                try:
                    page = context.new_page()
                    page.goto(self.live_server_url + reverse("core:index"))
                    expect(page.locator('link[rel="stylesheet"][href*="public_home_mobile.bundle.css"]')).to_have_attribute(
                        "media", "not all and (min-width: 768px)")
                    expect(page.locator('link[rel="stylesheet"][href*="public_home_desktop.bundle.css"]')).to_have_attribute(
                        "media", "(min-width: 768px)")
                    # The billing toggle is enhanced by JavaScript. Without
                    # scripts, monthly prices and native comparison remain usable.
                    pricing = page.locator("[data-lpp-pricing]")
                    expect(pricing.locator("[data-pricing-toggle]")).to_be_hidden()
                    expect(pricing.locator('[data-pricing-plan="pro"] [data-plan-price]')).to_have_text("$20 / month")
                    comparison = pricing.locator("#pricing-comparison")
                    comparison.locator("summary").click()
                    expect(comparison.locator("table")).to_be_visible()
                    expect(comparison.locator("table")).to_contain_text("$16 / month · billed annually at $192")
                    if width < 768:
                        expect(page.locator(".lpm-simple-home")).to_be_visible()
                        expect(page.locator("[data-lpp-intelligence]")).to_be_hidden()
                    else:
                        expect(page.locator(".lpm-simple-home")).to_be_hidden()
                        expect(page.locator("[data-lpp-intelligence]")).to_be_visible()
                finally:
                    context.close()


@unittest.skipUnless(os.environ.get("LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E") == "1",
                     "Opt-in public authenticated Chromium acceptance")
class AuthenticatedPublicNavigationBrowserTests(StaticLiveServerTestCase):
    def test_closed_mobile_menu_does_not_fetch_profile_image_or_full_icon_font(self):
        from django.conf import settings
        from apps.accounts.models import ClientProfile, User
        from playwright.sync_api import sync_playwright, expect

        user = User.objects.create_user(
            email="public-navigation-browser@example.com", password="StrongPass123!",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
            required_password_reset=False,
        )
        profile, _ = ClientProfile.objects.update_or_create(
            user=user, defaults={"profile_photo": "client-profiles/public-nav-browser.jpg",
                                 "onboarding_completed": True},
        )
        self.client.force_login(user)
        cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        photo_path = profile.profile_photo.url
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                for width in (390, 1440):
                    with self.subTest(width=width):
                        context = browser.new_context(viewport={"width": width, "height": 844})
                        try:
                            context.add_cookies([{"name": settings.SESSION_COOKIE_NAME,
                                "value": cookie, "url": self.live_server_url}])
                            page = context.new_page()
                            requests, errors = [], []
                            page.on("request", lambda request: requests.append(request.url))
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.route("**/client-profiles/public-nav-browser.jpg",
                                lambda route: route.fulfill(status=200, content_type="image/svg+xml",
                                    body='<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="blue"/></svg>'))
                            page.goto(self.live_server_url + reverse("core:products"))
                            nav = page.locator("[data-lpp-navigation]")
                            expect(nav).to_have_attribute("data-lpp-enhanced", "")
                            self.assertFalse(any("bootstrap-icons" in url for url in requests), requests)
                            expect(page.locator("html")).not_to_have_attribute("data-lpp-icon-fallback", "")
                            avatar = nav.locator(".lpp-nav__avatar")
                            if width < 1280:
                                expect(nav.locator("#lpp-nav-content")).to_be_hidden()
                                expect(avatar).to_have_attribute("data-lpp-nav-image", photo_path)
                                self.assertFalse(any(photo_path in url for url in requests), requests)
                                nav.locator(".lpp-nav__toggle").click()
                                avatar.scroll_into_view_if_needed()
                            expect(avatar).to_be_visible()
                            expect(avatar).to_have_attribute("src", photo_path)
                            page.wait_for_function("document.querySelector('.lpp-nav__avatar').naturalWidth > 0 && document.querySelector('.lpp-nav__avatar').complete")
                            nav.locator(".lpp-nav__account > summary").click()
                            expect(nav.locator("#lpp-nav-account")).to_be_visible()
                            settings_link = nav.locator("#lpp-nav-account").get_by_role("link", name="Account Settings")
                            expect(settings_link).to_be_visible()
                            self.assertTrue(settings_link.locator(".bi-gear").evaluate("(el) => !!getComputedStyle(el, '::before').getPropertyValue('--lpp-icon-shape').trim()"))
                            nav.locator("[data-notification-open]").click()
                            expect(page.locator("#notification-drawer")).to_be_visible()
                            page.locator("[data-notification-close]").click()
                            expect(page.locator("#notification-drawer")).to_be_hidden()
                            self.assertFalse(any("bootstrap-icons" in url for url in requests), requests)
                            self.assertEqual(errors, [])
                        finally:
                            context.close()
            finally:
                browser.close()

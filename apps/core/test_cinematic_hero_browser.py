"""Opt-in Chromium acceptance tests for HP3."""
import os
import unittest

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse


@unittest.skipUnless(os.environ.get("LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E") == "1",
                     "Opt-in homepage Chromium acceptance tests")
class CinematicHeroBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        self.addCleanup(self.playwright.stop)
        self.browser = self.playwright.chromium.launch(headless=True)
        self.addCleanup(self.browser.close)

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
            assert_red(hero.locator('[data-lpp-story="platform"] .lpp-button--primary'))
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

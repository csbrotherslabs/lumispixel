"""Opt-in browser checks for the studio sharing form."""
import os
from pathlib import Path

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from playwright.sync_api import sync_playwright


class SettingsBrowserTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(executable_path=os.getenv("SS1_BROWSER_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def display(self, width, eligible=True):
        page = self.browser.new_page(viewport={"width": width, "height": 740})
        self.addCleanup(page.close)
        html = render_to_string("photographer_workspace/galleries/sharing_form.html", {
            "gallery": {"name": "Ana & Alex <Wedding>"},
            "policy": {"share_gallery": True, "get_watermark_display": "Preview Only"},
            "prefs": {"show_title": True, "show_cover": True, "allow_photo_sharing": True},
            "cover": "cover.jpg" if eligible else "", "eligible": eligible,
            "editable": True, "downloads_enabled": eligible, "domain": "lumispixel.example",
        })
        page.set_content('<!doctype html><meta charset="utf-8">' + html)
        assets = Path(__file__).resolve().parents[2] / "static"
        page.add_style_tag(path=str(assets / "css/sharing_settings.css"))
        page.add_script_tag(path=str(assets / "js/sharing_settings.js"))
        return page

    def test_responsive_layout_and_preview(self):
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                page = self.display(width)
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                controls = page.locator("fieldset").bounding_box()
                preview = page.locator("aside").bounding_box()
                if width > 800:
                    self.assertGreater(preview["x"], controls["x"])
                else:
                    self.assertLess(preview["y"], controls["y"])
                    self.assertLessEqual(page.locator("button").bounding_box()["y"], 695)
                title = page.locator("[data-name]")
                page.locator("[name=show_title]").click()
                self.assertEqual(title.inner_text(), "LumisPixel Gallery")
                page.locator("[name=show_title]").press("Space")
                self.assertEqual(title.inner_text(), "Ana & Alex <Wedding>")
                page.locator("[name=show_cover]").click()
                self.assertIn("hero-", page.locator("img").get_attribute("src"))
                page.locator("[name=share_gallery]").click()
                self.assertEqual(title.inner_text(), "LumisPixel Gallery")

    def test_private_and_download_disabled(self):
        page = self.display(390, eligible=False)
        self.assertTrue(page.locator("[name=allow_photo_sharing]").is_disabled())
        page.locator("[name=show_cover]").click()
        self.assertEqual(page.locator("[data-name]").inner_text(), "LumisPixel Gallery")
        self.assertIn("hero-", page.locator("img").get_attribute("src"))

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
            "gallery_permissions": {"watermark": "preview", "watermark_density": 3},
            "watermark_options": [("preview", "Preview only"), ("none", "None")],
            "permission_groups": [{"title": "Downloads", "items": [
                ("download_images", "Download photos", "download", eligible),
                ("download_originals", "Originals", "file-earmark", False),
            ]}],
            "stable_gallery_url": "https://lumispixel.example/galleries/g/test/",
            "cover": "cover.jpg" if eligible else "", "eligible": eligible,
            "editable": True, "downloads_enabled": eligible, "domain": "lumispixel.example",
        })
        page.set_content('<!doctype html><meta charset="utf-8"><div class="ca">'
                         '<p class="ca-warning"></p><input type="radio" name="visibility" '
                         'value="public" checked form="client-access-settings">' + html +
                         '<div class="ca-save"><span data-permissions-status></span>'
                         '<button form="client-access-settings" type="reset">Discard</button>'
                         '<button form="client-access-settings" type="submit">Save changes</button></div></div>')
        assets = Path(__file__).resolve().parents[2] / "static"
        page.add_style_tag(path=str(assets / "css/sharing_settings.css"))
        page.add_script_tag(path=str(assets / "js/sharing_settings.js"))
        page.add_script_tag(path=str(assets / "js/photographer_gallery_permissions.js"))
        return page

    def test_responsive_layout_and_preview(self):
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                page = self.display(width)
                self.assertTrue(page.locator(".ss-settings").evaluate("e => e.scrollWidth <= e.clientWidth"))
                controls = page.locator(".ss-settings fieldset").bounding_box()
                preview = page.locator(".ss-settings aside").bounding_box()
                if width > 800:
                    self.assertGreater(preview["x"], controls["x"])
                else:
                    self.assertLess(preview["y"], controls["y"])
                self.assertEqual(page.locator("#client-share [name=share_gallery]").count(), 1)
                self.assertEqual(page.locator("[name=share_gallery]").count(), 1)
                self.assertEqual(page.locator("#client-share [data-copy-stable-gallery]").count(), 1)
                title = page.locator("[data-name]")
                page.locator("[name=show_title]").click()
                self.assertEqual(title.inner_text(), "LumisPixel Gallery")
                page.locator("[name=show_title]").press("Space")
                self.assertEqual(title.inner_text(), "Ana & Alex <Wedding>")
                page.locator("[name=show_cover]").click()
                self.assertIn("hero-", page.locator(".ss-card img").get_attribute("src"))
                page.locator("[name=share_gallery]").click()
                self.assertEqual(title.inner_text(), "LumisPixel Gallery")

    def test_private_and_download_disabled(self):
        page = self.display(390, eligible=False)
        self.assertTrue(page.locator("[name=allow_photo_sharing]").is_disabled())
        page.locator("[name=show_cover]").click()
        self.assertEqual(page.locator("[data-name]").inner_text(), "LumisPixel Gallery")
        self.assertIn("hero-", page.locator(".ss-card img").get_attribute("src"))

    def test_one_form_and_discard(self):
        page = self.display(390)
        page.locator("[name=show_title]").click()
        page.locator("[name=download_images]").click()
        self.assertTrue(page.locator("[name=allow_photo_sharing]").is_disabled())
        payload = page.locator("#client-access-settings").evaluate(
            "f => Object.fromEntries(new FormData(f))"
        )
        self.assertEqual(payload["action"], "save_access")
        self.assertIn("show_cover", payload)
        self.assertNotIn("show_title", payload)
        self.assertNotIn("allow_photo_sharing", payload)
        page.get_by_text("Discard", exact=True).click()
        page.wait_for_function("document.querySelector('.ca-save').hidden")
        self.assertTrue(page.locator("[name=allow_photo_sharing]").is_checked())
        self.assertEqual(page.locator("[data-name]").inner_text(), "Ana & Alex <Wedding>")

"""Opt-in browser checks for the studio sharing form."""
import os
from pathlib import Path

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from playwright.sync_api import sync_playwright

from .watermarks import DEFAULTS, POSITIONS, SIZES, STYLES


class SettingsBrowserTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(executable_path=os.getenv("SS1_BROWSER_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def display(self, width, eligible=True, pending=False):
        page = self.browser.new_page(viewport={"width": width, "height": 740})
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        self.addCleanup(self.assertEqual, errors, [])
        html = render_to_string("photographer_workspace/galleries/sharing_form.html", {
            "gallery": {"name": "Ana & Alex <Wedding>"},
            "social_styles": STYLES, "social_options": DEFAULTS, "social_positions": POSITIONS,
            "social_sizes": SIZES, "permissions_pending": pending,
            "policy": {"share_gallery": not pending, "get_watermark_display": "Preview Only"},
            "prefs": {"show_title": True, "show_cover": True, "allow_photo_sharing": True},
            "gallery_permissions": {"watermark": "preview", "watermark_density": 3},
            "watermark_options": [("none", "None"), ("preview", "Preview only"), ("all", "All images")],
            "permission_groups": [{"title": "Downloads", "items": [
                ("download_images", "Download photos", "download", eligible),
                ("download_originals", "Originals", "file-earmark", False),
            ]}, {"title": "Client feedback", "items": [
                ("favorite_photos", "Favorite photos", "heart", True),
                ("comment", "Comments", "chat", False),
            ]}],
            "stable_gallery_url": "https://lumispixel.example/galleries/g/test/",
            "previews_enabled": True,
            "cover": "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==" if eligible else "", "eligible": eligible,
            "editable": True, "downloads_enabled": eligible, "domain": "lumispixel.example",
        })
        page.set_content('<!doctype html><meta charset="utf-8"><body class="lp-gallery-workspace-v2"><main class="lp-go-shell"><div id="gallery-access" class="lp-access lp-access-modern ca">'
                         '<button data-open-invite></button><form id="ca-invite"></form>'
                         '<dialog id="ca-dialog"><button data-close></button></dialog>'
                         '<p class="ca-warning"></p><input type="radio" name="visibility" '
                         'value="public" checked form="client-access-settings">' + html +
                         '<div class="ca-save"><span data-permissions-status></span>'
                         '<button form="client-access-settings" type="reset">Discard</button>'
                         '<button form="client-access-settings" type="submit">Save changes</button></div></div></main>')
        assets = Path(__file__).resolve().parents[2] / "static"
        for sheet in ("photographer_gallery_client_access_refresh", "photographer_gallery_client_access_actions",
                      "photographer_gallery_permissions", "gallery_workspace_review", "gallery_access",
                      "gallery_access_sections", "sharing_settings", "social_cards"):
            page.add_style_tag(path=str(assets / "css" / (sheet + ".css")))
        page.add_script_tag(path=str(assets / "js/sharing_settings.js"))
        page.add_script_tag(path=str(assets / "js/photographer_gallery_permissions.js"))
        page.add_script_tag(path=str(assets / "js/social_cards.js"))
        return page

    def test_responsive_layout_and_preview(self):
        for width in (1440, 390, 320):
            with self.subTest(width=width):
                page = self.display(width)
                self.assertTrue(page.locator(".ca-save").is_hidden())
                self.assertTrue(page.locator("#client-share").evaluate("e => e.scrollWidth <= e.clientWidth"))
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
                self.assertTrue(page.locator(".ss-card img").is_hidden())
                page.locator("[name=share_gallery]").click()
                self.assertEqual(title.inner_text(), "LumisPixel Gallery")

    def test_private_and_download_disabled(self):
        page = self.display(390, eligible=False)
        self.assertTrue(page.locator("[name=allow_photo_sharing]").is_disabled())
        page.locator("[name=show_cover]").click()
        self.assertEqual(page.locator("[data-name]").inner_text(), "LumisPixel Gallery")
        self.assertTrue(page.locator(".ss-card img").is_hidden())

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

    def test_qr_reset_and_failed_cover(self):
        page = self.display(390)
        page.locator(".ss-card img").wait_for(state="visible")
        self.assertEqual(page.locator("[data-preview-state]").inner_text(), "Ready")
        page.locator(".ss-card img").dispatch_event("error")
        self.assertEqual(page.locator("[data-preview-state]").inner_text(), "Fallback")
        self.assertTrue(page.locator(".ss-card img").is_hidden())
        page.locator("[data-open-qr]").click()
        self.assertTrue(page.locator(".ss-dialog").is_visible())
        page.keyboard.press("Escape")
        self.assertTrue(page.locator(".ss-dialog").is_hidden())
        page.locator("[name=share_gallery]").click()
        self.assertTrue(page.locator("[name=show_cover]").is_disabled())
        page.on("dialog", lambda dialog: dialog.accept())
        page.locator("[data-permissions-reset]").click()
        self.assertTrue(page.locator("[name=show_cover]").is_enabled())
        self.assertEqual(page.locator("[name=view_gallery]").count(), 0)

    def test_shared_grid_and_intrinsic_qr_size(self):
        for width in (1440, 850, 768, 390, 320):
            with self.subTest(width=width):
                page = self.display(width)
                page.evaluate("""async () => {
                    const qr = document.querySelector('.ss-thumb img');
                    qr.src = 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512"/>';
                    await qr.decode();
                    document.querySelector('[data-native-share]').hidden = false;
                }""")
                self.assertEqual(page.locator(".ss-thumb").bounding_box()["width"], 72)
                self.assertEqual(page.locator(".ss-thumb img").bounding_box()["height"], 70)
                for panel in page.locator(".ca-box").all():
                    self.assertTrue(panel.evaluate("e => e.scrollWidth <= e.clientWidth"))
                for selector in (".lp-permission-group:last-child", ".lp-protection-watermarks", ".ss-layout aside"):
                    right = page.locator(selector).bounding_box()
                    first = page.locator(".lp-permission-group").first.bounding_box()
                    self.assertAlmostEqual(first["width"], right["width"], delta=1)
                    offset = first["width"] + 32 if width > 820 else 0
                    self.assertAlmostEqual(right["x"], first["x"] + offset, delta=1)
                for selector in (".lp-toggle-grid label > i", ".lp-inline-toggle > i", "[name=share_gallery]"):
                    box = page.locator(selector).first.bounding_box()
                    self.assertEqual((box["width"], box["height"]), (44, 24))
                page.locator(".ss-thumb").click()
                self.assertTrue(page.locator(".ss-dialog").is_visible())
                page.locator("[data-close-qr]").click()
                self.assertTrue(page.locator(".ca-save").is_hidden())

    def test_permission_rows_and_preview_balance_in_workspace(self):
        for width in (1442, 1519, 390):
            with self.subTest(width=width):
                page = self.display(width)
                for group in page.locator(".lp-toggle-grid").all():
                    first, second = [row.bounding_box() for row in group.locator("label").all()]
                    self.assertGreaterEqual(second["y"], first["y"] + first["height"] - 0.5)
                    self.assertAlmostEqual(second["x"], first["x"], delta=1)
                    self.assertAlmostEqual(first["width"], group.bounding_box()["width"], delta=1)
                card = page.locator(".ss-card").bounding_box()
                heading = page.locator(".ss-heading").bounding_box()
                self.assertAlmostEqual(card["x"], heading["x"], delta=1)
                self.assertLessEqual(card["width"], 520)
                if width > 820:
                    legend = page.locator(".ss-settings legend").bounding_box()
                    self.assertAlmostEqual(heading["y"], legend["y"], delta=1)
                    art = page.locator(".ss-art").bounding_box()
                    self.assertAlmostEqual(art["height"], art["width"] * 630 / 1200, delta=1)

    def test_first_save_without_toggle_workaround(self):
        for width in (390, 1440):
            page = self.display(width, eligible=False, pending=True)
            self.assertTrue(page.locator(".ca-save").is_hidden())
            button = page.get_by_role("button", name="Save client permissions")
            self.assertTrue(button.is_visible())
            page.evaluate("""document.querySelector('#client-access-settings').addEventListener('submit', e => {
                e.preventDefault();
                window.firstSave = Object.fromEntries(new FormData(e.target));
            })""")
            button.click()
            data = page.evaluate("window.firstSave")
            self.assertEqual(data["action"], "save_access")
            self.assertNotIn("share_gallery", data)
            self.assertNotIn("download_images", data)
            page.on("dialog", lambda dialog: dialog.accept())
            page.locator("[data-permissions-reset]").click()
            self.assertFalse(page.locator("[name=share_gallery]").is_checked())
            self.assertFalse(page.locator("[name=download_images]").is_checked())

    def test_social_watermark_customization_and_discard(self):
        for width in (1440, 390, 320):
            page = self.display(width)
            page.evaluate("""() => {
              window.loads = 0;
              const tile = document.createElement('canvas');
              tile.width = tile.height = 20;
              tile.getContext('2d').fillRect(0,0,20,20);
              const src = tile.toDataURL();
              const white = document.querySelector('[data-cover]').dataset.cover;
              window.fetch = async () => {
                window.loads++;
                return {ok:true, json:async()=>({cover:white, crop:{x:50,y:50,zoom:100},
                  layers:{medium:src,large:src,3:white}})};
              };
            }""")
            page.locator(".ss-watermark summary").click()
            live = page.locator(".ss-art canvas")
            live.wait_for(timeout=3000)
            style = page.locator("[name=social_style]")
            self.assertTrue(style.locator("option[value=none]").evaluate("option => option.disabled"))
            self.assertTrue(style.locator("option[value=logo]").evaluate("option => option.disabled"))
            style.select_option("text")
            page.locator("[name=social_position]").select_option("br")
            page.locator("[name=social_size]").select_option("large")
            page.locator("[name=social_opacity]").press("ArrowLeft")
            self.assertEqual(page.locator("[data-mark-percent]").inner_text(), "74%")
            self.assertTrue(page.locator(".ss-watermark").evaluate("e=>e.scrollWidth <= e.clientWidth"))
            style.select_option("repeat")
            self.assertTrue(page.locator("[data-placement]").is_hidden())
            pixels = live.evaluate("""e => [105,315,525].flatMap(y =>
                [200,600,1000].map(x => e.getContext('2d').getImageData(x,y,1,1).data[0]))""")
            self.assertTrue(all(64 <= channel <= 68 for channel in pixels), pixels)
            self.assertEqual(page.evaluate("window.loads"), 1)
            page.locator("[data-expand]").click(timeout=3000)
            self.assertTrue(page.locator(".ss-zoom").is_visible())
            page.keyboard.press("Escape")
            self.assertFalse(page.locator(".ss-zoom").is_visible())
            page.get_by_text("Discard", exact=True).click()
            page.wait_for_function("document.querySelector('.ca-save').hidden")
            self.assertEqual(style.input_value(), "inherit")
            self.assertTrue(page.locator("[data-mark-controls]").is_hidden())

    def test_editor_restriction_and_failed_load(self):
        for eligible in (False, True):
            page = self.display(390, eligible=eligible)
            page.evaluate("window.loads=0; window.fetch=async()=>{window.loads++;return {ok:false}}; void 0")
            page.locator(".ss-watermark summary").click()
            page.locator("[name=social_style]").select_option("text")
            self.assertEqual(page.evaluate("window.loads"), int(eligible))
            self.assertTrue(page.locator(".ss-art canvas").is_hidden())
            self.assertEqual(page.locator("[data-preview-state]").inner_text(),
                             "Unavailable" if eligible else "Restricted")

    def cards(self, width):
        page = self.display(width)
        page.set_default_timeout(4000)
        page.evaluate("""() => {
          const c=document.createElement('canvas');
          c.width=1200; c.height=630;
          c.getContext('2d').fillRect(0,0,1200,630);
          const jpeg=c.toDataURL('image/jpeg').split(',')[1];
          window.allowed=true;
          window.fetch=async path => path.includes('version=') ? {status:allowed?204:409} :
            {ok:true,json:async()=>({jpeg,version:'abc',brand:'Studio',title:'Sunset',marked:true})};
          navigator.canShare=()=>true;
          navigator.share=async payload=>window.sent=payload;
        }""")
        page.locator("[data-native-share]").click()
        page.locator("[data-download-card]").wait_for(timeout=15000)
        return page

    def test_cards_layout_design_format_and_download(self):
        from PIL import Image

        for width in (1440, 390, 320):
            page = self.cards(width)
            self.assertTrue(page.locator("#lp-social").evaluate("e=>e.scrollWidth<=e.clientWidth"))
            proof = page.locator("[data-enlarge-card] canvas")
            colors = set()
            for design in ("Editorial", "Classic", "Cinema"):
                page.locator(f"[data-design={design}]").click()
                colors.add(proof.evaluate("e=>e.getContext('2d').getImageData(0,0,1,1).data[1]"))
            self.assertEqual(len(colors), 3)
            page.locator("[data-enlarge-card]").click()
            self.assertTrue(page.locator("#lp-social-large").is_visible())
            page.keyboard.press("Escape")
            for design in ("Editorial", "Classic", "Cinema"):
                page.locator(f"[data-design={design}]").click()
                for shape, height in (("square", 1080), ("story", 1920)):
                    with self.subTest(width=width, design=design, shape=shape):
                        page.locator(f"[data-format={shape}]").click()
                        download = page.locator("[data-download-card]")
                        download.wait_for(timeout=15000)
                        with page.expect_download() as event:
                            download.click()
                        self.assertEqual(event.value.suggested_filename, f"LumisPixel-{design}-{shape}.jpg")
                        with Image.open(event.value.path()) as jpg:
                            self.assertEqual(jpg.format, "JPEG")
                            self.assertEqual(jpg.size, (1080, height))
                            self.assertFalse(jpg.getexif())
                            # Center of the test cover is black. The template must keep it visible.
                            self.assertLess(max(jpg.getpixel((540, height // 2))), 15)
                            self.assertAlmostEqual(jpg.getpixel((5, 5))[1],
                                                   {"Editorial":250, "Classic":255, "Cinema":20}[design], delta=3)
            self.assertTrue(page.locator(".ca-save").is_hidden())

    def test_cards_single_caption_and_recheck(self):
        page = self.cards(390)
        page.locator("[data-send-card]").click()
        page.wait_for_function("window.sent?.files?.length === 1")
        self.assertEqual(page.evaluate("sent.files[0].type"), "image/jpeg")
        self.assertEqual(page.evaluate("Object.keys(sent).sort()"), ["files", "text"])
        self.assertEqual(page.evaluate("sent.text"), "https://lumispixel.example/galleries/g/test/")
        page.evaluate("window.allowed=false; window.sent=null")
        page.locator("[data-send-card]").click()
        page.locator("[data-empty]").wait_for()
        self.assertTrue(page.locator("[data-download-card]").is_hidden())
        self.assertIsNone(page.evaluate("window.sent"))
        page.locator("[data-mode=link]").click()
        page.locator("[data-send-card]").click()
        self.assertEqual(page.evaluate("sent.url"), "https://lumispixel.example/galleries/g/test/")
        page.locator("[data-mode=photo]").click()
        self.assertTrue(page.locator("[data-panel=photo] a").is_visible())

    def test_studio_card_example_cannot_export_or_charge(self):
        page = self.display(390)
        page.set_default_timeout(4000)
        page.evaluate("""() => {
          document.querySelector('.ss-card').dataset.enabled='no';
          const src=document.querySelector('[data-cover]').dataset.cover;
          window.loads=[];
          window.fetch=async path=>{
            loads.push(path);
            return {ok:true,json:async()=>({cover:src,crop:{x:50,y:50,zoom:100},layers:{3:src}})};
          };
        }""")
        page.locator("[data-native-share]").click()
        page.locator("[data-enlarge-card]").wait_for()
        page.locator("[data-format=story]").click()
        self.assertIn("Studio preview only", page.locator("[data-protection]").inner_text())
        self.assertTrue(page.locator("[data-instructions]").is_hidden())
        self.assertTrue(page.locator("[data-download-card]").is_hidden())
        self.assertTrue(page.locator("[data-send-card]").is_hidden())
        self.assertEqual(page.evaluate("loads"), ["?tab=client-access&social_editor=1"])

    def test_cards_unsaved_and_restricted_do_not_request_files(self):
        for eligible in (False, True):
            page = self.display(390, eligible=eligible)
            page.set_default_timeout(4000)
            if eligible:
                page.locator("[name=show_title]").click()
            page.evaluate("() => {window.loads=0; window.fetch=async()=>{window.loads++}}")
            page.locator("[data-native-share]").click()
            page.locator("[data-mode=card]").click()
            self.assertTrue(page.locator("[data-empty]").is_visible())
            self.assertTrue(page.locator("[data-download-card]").is_hidden())
            self.assertEqual(page.evaluate("loads"), 0)

    def test_share_mode_navigation_remains_stationary(self):
        for width in (1440, 390, 320):
            page = self.cards(width)
            card = page.locator("[data-mode=card]")
            start = card.bounding_box()
            for mode in ("link", "photo", "card"):
                page.locator(f"[data-mode={mode}]").click()
                self.assertTrue(page.locator(f"[data-panel={mode}]").is_visible())
                for axis in ("x", "y"):
                    self.assertAlmostEqual(card.bounding_box()[axis], start[axis], delta=1)
                if mode == "link":
                    field = page.locator(".lp-sc-url")
                    self.assertTrue(field.is_visible())
                    self.assertEqual(field.input_value(), page.locator("#stable-gallery-url").input_value())
                if mode == "photo":
                    link = page.locator(".lp-sc-open")
                    self.assertEqual(link.get_attribute("href"), page.locator("#stable-gallery-url").input_value())
                    self.assertGreaterEqual(link.bounding_box()["height"], 44)
            page.locator("[data-enlarge-card]").wait_for()

    def test_phone_session_rechecks_and_keeps_key_out_of_share(self):
        import base64
        import json
        from io import BytesIO
        from uuid import uuid4
        from PIL import Image
        from .ss1_device import DATA, PAGE, SUNSET, device_gateway
        from .ss1_stage import Selection

        item = Selection(SUNSET, uuid4())
        origin = "https://device-test.trycloudflare.com"
        key = "k" * 43
        app = device_gateway(item, origin, key)
        output = BytesIO()
        Image.new("RGB", (1200, 630), "blue").save(output, "JPEG")
        page = self.browser.new_page(viewport={"width": 390, "height": 844})
        self.addCleanup(page.close)
        page.set_default_timeout(4000)
        page.add_init_script("""navigator.canShare=()=>true;
          navigator.share=async payload=>window.sent=payload;""")
        checks = []

        def route(request_route):
            request = request_route.request
            self.assertNotIn(key, request.url)
            if request.url == origin + PAGE:
                headers = []
                body = b"".join(app({"HTTP_HOST":origin[8:], "PATH_INFO":PAGE, "REQUEST_METHOD":"GET"},
                                    lambda _, items: headers.extend(items)))
                request_route.fulfill(status=200, headers=dict(headers), body=body)
            elif request.url == origin + DATA:
                self.assertEqual(request.headers.get("x-ss1-device"), key)
                if "x-ss1-version" in request.headers:
                    checks.append(request.headers["x-ss1-version"])
                    request_route.fulfill(status=204)
                else:
                    request_route.fulfill(status=200, content_type="application/json", body=json.dumps(dict(
                        jpeg=base64.b64encode(output.getvalue()).decode(), version="approved",
                        title="SS1 Sunset Test", brand="Studio", marked=True, path=item.short_path)))
            else:
                request_route.abort()

        page.route("**/*", route)
        page.goto(origin + PAGE + "#" + key)
        page.locator("[data-send-card]").click()
        page.wait_for_function("window.sent?.files?.length===1")
        self.assertEqual(checks, ["approved"])
        self.assertEqual(page.url, origin + PAGE)
        self.assertEqual(page.evaluate("Object.keys(sent).sort()"), ["files", "text"])
        self.assertEqual(page.evaluate("sent.text"), origin + item.short_path)
        self.assertNotIn(key, page.evaluate("JSON.stringify(sent)"))
        page.locator("[data-mode=link]").click()
        page.locator("[data-send-card]").click()
        self.assertEqual(page.evaluate("sent.url"), origin + item.short_path)

    def test_card_no_caption_support_is_explicit(self):
        page = self.cards(390)
        page.evaluate("navigator.canShare = data => !data.text && data.files.length === 1; void 0")
        page.locator("[data-design=Cinema]").click()
        send = page.locator("[data-send-card]")
        send.wait_for(timeout=15000)
        self.assertEqual(send.inner_text(), "Share image only")
        send.click()
        page.wait_for_function("window.sent?.files?.length===1")
        self.assertEqual(page.evaluate("Object.keys(sent)"), ["files"])
        page.locator("[data-copy-card]").click()
        self.assertEqual(page.locator("[data-manual]").input_value(),
                         "https://lumispixel.example/galleries/g/test/")

    def test_card_cancel_and_failed_caption_do_not_auto_send(self):
        page = self.cards(390)
        page.evaluate("""() => {
          window.calls=0;
          window.failure='AbortError';
          navigator.share=async data=>{
            calls++;
            if(data.text) throw new DOMException('Test',failure);
            window.sent=data;
          };
        }""")
        send = page.locator("[data-send-card]")
        send.click()
        page.wait_for_function("calls===1 && !document.querySelector('[data-send-card]').disabled")
        self.assertEqual(send.inner_text(), "Share card")
        page.evaluate("window.failure='TypeError'")
        send.click()
        page.wait_for_function("document.querySelector('[data-send-card]').textContent==='Share image only'")
        self.assertEqual(page.evaluate("calls"), 2)
        page.evaluate("window.allowed=false")
        send.click()
        page.locator("[data-empty]").wait_for()
        self.assertEqual(page.evaluate("calls"), 2)

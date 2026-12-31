"""Opt-in Chromium checks of actual gallery templates with simulated device APIs."""
from io import BytesIO
import os
from pathlib import Path
from types import SimpleNamespace as Record
from urllib.parse import urlsplit
from uuid import UUID

from django.urls import reverse
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, override_settings
from apps.social_previews.links import gallery_url, share_url
from PIL import Image
from playwright.sync_api import sync_playwright


@override_settings(SOCIAL_PREVIEWS_ENABLED=False, PUBLIC_BASE_URL="https://lumispixel.example")
class SharingInterfaceTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(executable_path=os.getenv("SS1_BROWSER_PATH"))
        cls.addClassCleanup(cls.browser.close)
        buffer = BytesIO()
        Image.new("RGB", (1200, 630), "#986542").save(buffer, "JPEG")
        cls.jpeg = buffer.getvalue()

    def display(self, design, width, *, owner=False, remaining=3, native=True, share=True,
                download=True, file_sharing=True, target="", accent="#285B44", signed_in=False, empty=False, cover=True,
                matrix=False, preview=False, semantic=False):
        key = UUID("6132c83e-b708-45ca-9f04-327c49a1dd27")
        request = RequestFactory().get("/")
        stable = share_url(request, key)
        self.canonical = gallery_url(request, key)
        policy = Record(share_gallery=share, view_gallery=True, watermark="none")
        gallery = Record(name="Michael & Sarah — The Wedding", visibility="public", public_id=key,
                         status="published", archived_at=None, deleted_at=None, expires_at=None,
                         permissions=policy, photographer=Record(business_name="Samuel Photography"),
                         cover_image=cover, cover_desktop_url="/desktop.jpg", cover_mobile_url="/mobile.jpg")
        if not file_sharing:
            gallery.sharing_preferences = Record(allow_photo_sharing=False, show_title=False)
        ctx = dict(request=RequestFactory().get("/"), gallery=gallery, gallery_brand="Samuel Photography",
                   permissions=policy, gallery_settings=Record(accent_color=accent), can_share_gallery=share,
                   can_download=download, remaining_downloads=remaining, is_gallery_owner=owner,
                   access_token=None if owner else "private-token", stable_gallery_url=stable, canonical_gallery_url=self.canonical,
                   csrf_token="x"*32, photo_page=Record(linked_photo=target), gallery_photo_total=2,
                   photos=[Record(pk=i, delivery_url="/frame.jpg", thumbnail_url="/frame.jpg") for i in (4, 8)])
        if semantic:
            ctx["semantic_search_available"] = True
        if matrix:
            gallery.name = "Portraits " * 18
            gallery.description = "An extended celebration with family and friends. " * 24 + "Final line."
            ctx.update(gallery_brand="Studio" * 24, is_photographer_preview=preview,
                       preview_share=preview, can_share_gallery=not preview,
                       albums=[Record(pk=i, name=f"Reception {i}", photo_count=i) for i in range(1, 9)])
            ctx["photo_page"].engagement = dict(totals=[("views", "Views", 1000000)],
                                                activities=[("views", "Viewed", 0)])
        if empty:
            ctx.update(photos=[], gallery_photo_total=0, albums=[])
        if signed_in:
            ctx["request"].user = Record(is_authenticated=True, has_client_profile=True,
                client_profile=Record(profile_photo=Record(url="/avatar.jpg")),
                email="a-long-account-email-address@example.com", get_full_name="Test Client", get_username="client")
            ctx.update(professional_url="/professional/", professional_active=True)
            account = render_to_string("galleries/components/gallery_account.html", ctx)
        folder = "galleries/" if design == "client_gallery" else "galleries/designs/"
        html = render_to_string(folder + design + ".html", ctx)
        p = self.browser.new_page(viewport={"width": width, "height": 844 if width > 360 else 667})
        self.addCleanup(p.close)
        p.set_default_timeout(3000)
        errors = []
        p.on("pageerror", lambda err: errors.append(str(err)))
        self.addCleanup(self.assertEqual, errors, [])
        def route(r):
            path = urlsplit(r.request.url).path
            if r.request.resource_type == "document":
                r.fulfill(content_type="text/html", body=html)
            elif path == reverse("galleries:gallery_account") and signed_in:
                r.fulfill(content_type="text/html", body=account)
            elif path.endswith("/share-photo/"):
                r.fulfill(content_type="image/jpeg", body=self.jpeg,
                          headers={"X-Downloads-Remaining": "2"} if remaining is not None and not owner else {})
            elif path.endswith(".jpg"):
                r.fulfill(content_type="image/jpeg", body=self.jpeg)
            elif path.endswith((".js", ".css")):
                asset = Path(__file__).resolve().parents[2] / "static" / path.split("/static/")[-1].lstrip("/")
                r.fulfill(path=asset) if asset.is_file() else r.fulfill(status=404)
            else:
                r.fulfill(json={"view_count": 1})
        p.route("**/*", route)
        p.add_init_script("""
          window.shared=[];window.copied=[];
          Object.defineProperty(navigator, 'clipboard', {value:{writeText:async value=>copied.push(value)}});
          navigator.canShare=()=>true;
          navigator.share=async payload=>{
            window.handoff = payload;
            shared.push(payload.files ? Object.keys(payload) : payload.url);
          };
        """ if native else "navigator.share=undefined; navigator.canShare=undefined;")
        p.goto(stable)
        return p, stable

    def fits(self, p, selector):
        p.locator(selector).wait_for()
        box = p.locator(selector).bounding_box()
        self.assertGreaterEqual(box["x"], -1)
        self.assertGreaterEqual(box["y"], -1)
        self.assertLessEqual(box["x"] + box["width"], p.viewport_size["width"] + 1)
        self.assertLessEqual(box["y"] + box["height"], p.viewport_size["height"] + 1)
        self.assertTrue(p.locator(selector).evaluate("el=>el.scrollWidth <= el.clientWidth + 1"))

    def test_designs(self):
        for name in ("standard_filterable", "story", "masonry", "cinematic"):
            for width in (1440, 390):
                with self.subTest(design=name, width=width):
                    p, stable = self.display(name, width)
                    self.fits(p, ".lp-gallery-nav")
                    self.assertEqual(p.get_by_role("link", name="LumisPixel home").get_attribute("href"), reverse("core:index"))
                    self.assertFalse(p.locator("[data-gallery-account]").count())
                    trigger = p.locator("[data-nav-share]")
                    self.assertEqual(trigger.count(), 1)
                    self.assertEqual(p.locator("[data-client-qr-open]:visible,[data-qr-open]:visible").count(),
                                     1)
                    self.assertEqual(p.locator("[data-glass-share]").count(), 1)
                    trigger.click()
                    self.fits(p, "[data-gallery-panel]")
                    self.assertEqual(p.locator(".lp-share-gallery").evaluate(
                        "el=>el.style.getPropertyValue('--share-accent')"), "#285B44")
                    p.click("[data-copy-gallery]")
                    self.assertEqual(p.evaluate("copied"), [stable])
                    p.click("[data-send-gallery]")
                    self.assertEqual(p.evaluate("shared"), [stable])
                    self.assertEqual(p.evaluate("handoff"), {"url": stable})
                    p.click("[data-toggle-qr]")
                    self.fits(p, "#lp-share-qr")
                    p.keyboard.press("Escape")
                    self.assertFalse(p.locator("[data-gallery-panel]").is_visible())
                    self.assertTrue(trigger.evaluate("el=>document.activeElement===el"))
                    if name == "cinematic":
                        p.locator('[data-open-gallery][data-filter="all"]').first.click()
                    p.locator("#photo-4 > a").first.click()
                    p.click("[data-viewer-share]")
                    self.fits(p, "[data-photo-panel]")
                    self.assertEqual(p.inner_text("[data-left-label]"), "3 downloads left")
                    p.click("[data-copy-photo]")
                    self.assertEqual(p.evaluate("copied.at(-1)"), self.canonical + "?photo=4")
                    self.assertEqual(p.evaluate("shared"), [stable])
                    self.assertTrue(p.locator("[data-selected-thumbnail]").is_visible())
                    p.click('[data-photo-share-action="prepare"]')
                    p.wait_for_function("shared.length === 2")
                    p.wait_for_selector('[data-photo-share-action="send"]')
                    self.assertEqual(p.inner_text("[data-left-label]"), "2 downloads left")
                    self.assertEqual(p.evaluate("shared.length"), 2)
                    self.assertEqual(p.evaluate("shared.at(-1)"), ["files"])
                    self.assertEqual(p.evaluate(
                        "handoff.files.map(file => [file instanceof File, file.name, file.type, file.size])"
                    ), [[True, "photo.jpg", "image/jpeg", len(self.jpeg)]])
                    p.keyboard.press("Escape")
                    self.assertTrue(p.locator(".lp-viewer").is_visible())
                    self.assertFalse(p.locator("[data-photo-panel]").is_visible())
                    p.close()

    def test_unlimited_and_owner_save_without_quota(self):
        for owner in (True, False):
            p, _ = self.display("standard_filterable", 320, owner=owner, remaining=3 if owner else None,
                                native=False, target="8")
            p.click("[data-viewer-share]")
            self.assertEqual(p.locator("[data-left-label]").count(), 0)
            self.assertEqual(p.locator(".lp-viewer").get_attribute("data-selected-photo"), "8")
            with p.expect_download(timeout=5000) as first:
                p.click('[data-photo-share-action="prepare"]')
            self.assertEqual(first.value.suggested_filename, "photo.jpg")
            self.fits(p, '[data-photo-share-action="save"]')
            self.assertFalse(p.locator('[data-photo-share-action="send"]').is_visible())
            with p.expect_download() as result:
                p.click('[data-photo-share-action="save"]')
            self.assertEqual(result.value.suggested_filename, "photo.jpg")

    def test_disabled_controls(self):
        p, _ = self.display("story", 390, share=False, download=False)
        self.assertEqual(p.locator("[data-viewer-share],[data-gallery-panel],[data-photo-export]").count(), 0)

    def test_link_only_and_light_accent(self):
        p, stable = self.display("masonry", 768, download=False, accent="#ffeeaa", target="4")
        p.click("[data-viewer-share]")
        self.assertEqual(p.locator("[data-photo-share-action]").count(), 0)
        p.click("[data-copy-photo]")
        self.assertEqual(p.evaluate("copied"), [self.canonical + "?photo=4"])
        p.keyboard.press("Escape")
        p.keyboard.press("Escape")
        p.locator("[data-client-qr-open]").click()
        self.assertEqual(p.locator("[data-copy-gallery]").evaluate("el=>getComputedStyle(el).color"), "rgb(0, 0, 0)")

    def test_photo_only_cancel_and_reopen(self):
        p, _ = self.display("story", 390, share=False)
        self.assertEqual(p.locator("[data-gallery-panel],[data-copy-photo]").count(), 0)
        p.locator("#photo-4 > a").first.click()
        p.click("[data-viewer-share]")
        p.evaluate("() => {navigator.share = async () => {throw new DOMException('Cancel','AbortError')}}")
        p.click('[data-photo-share-action="prepare"]')
        p.wait_for_selector("text=Sharing canceled.")
        p.keyboard.press("Escape")
        p.click("[data-viewer-share]")
        self.assertTrue(p.locator('[data-photo-share-action="send"]').is_visible())
        self.assertEqual(p.inner_text("[data-left-label]"), "2 downloads left")

    def test_manual_copy_and_no_native_share(self):
        p, stable = self.display("standard_filterable", 390, native=False)
        p.evaluate("Object.defineProperty(navigator,'clipboard',{value:undefined})")
        p.locator("[data-client-qr-open]:visible").first.click()
        self.fits(p, "#lp-share-qr")
        self.assertFalse(p.locator("[data-send-gallery]").is_visible())
        p.click("[data-copy-gallery]")
        self.assertEqual(p.locator("[data-gallery-panel] input[readonly]").input_value(), stable)
        self.assertTrue(p.locator("[data-gallery-panel] input[readonly]").is_visible())

    def test_fallback_gallery(self):
        p, _ = self.display("client_gallery", 390, remaining=None)
        p.click("[data-nav-share]")
        self.fits(p, "[data-gallery-panel]")
        p.keyboard.press("Escape")
        p.locator("#photo-4 > a").first.click()
        p.click("[data-viewer-share]")
        self.fits(p, "[data-photo-panel]")
        self.assertTrue(p.locator('[data-photo-share-action="prepare"]').is_visible())

    def test_disabled_files_keep_download_and_authorized_link(self):
        for design in ("story", "client_gallery"):
            with self.subTest(design=design):
                page, _ = self.display(design, 390, file_sharing=False)
                self.assertNotIn("Michael", page.title())
                self.assertGreater(page.locator("[data-photo-download]").count(), 0)
                self.assertEqual(page.locator("[data-photo-export],[data-photo-share-action]").count(), 0)
                page.locator("#photo-4 > a").first.click()
                page.click("[data-viewer-share]")
                self.assertTrue(page.locator("[data-copy-photo]").is_visible())

    def test_signed_in_account(self):
        for width in (320, 1440):
            with self.subTest(width=width):
                p, _ = self.display("standard_filterable", width, signed_in=True)
                trigger = p.locator(".lp-gallery-profile > summary")
                trigger.click()
                self.fits(p, "#gallery-account-panel")
                self.assertEqual(trigger.locator("img").get_attribute("src"), "/avatar.jpg")
                panel = p.locator("#gallery-account-panel")
                self.assertIn("Test Client", panel.inner_text())
                self.assertEqual(panel.get_by_text("Account Settings").locator("..").get_attribute("href"),
                                 reverse("accounts:account-settings"))
                self.assertEqual(panel.locator("form[method=post]").get_attribute("action"), reverse("accounts:logout"))
                self.assertEqual(panel.get_by_text("Workspace Settings").count(), 0)
                panel.locator(".lp-switcher__trigger").click()
                self.fits(p, ".lp-switcher__panel")
                self.assertTrue(panel.get_by_text("My Professional Space").is_visible())
                p.keyboard.press("Escape")
                self.assertTrue(panel.is_visible())
                p.keyboard.press("Escape")
                self.assertFalse(panel.is_visible())
                self.assertTrue(trigger.evaluate("node => node === document.activeElement"))

    def test_activation_expiry_reuses_authorized_file(self):
        p, _ = self.display("story", 390, target="4")
        p.click("[data-viewer-share]")
        p.evaluate("""() => {
          window.exportsMade = 0;
          const original = window.fetch;
          window.fetch = (url, ...args) => {
            if (String(url).endsWith('/share-photo/')) exportsMade++;
            return original(url, ...args);
          };
          Object.defineProperty(navigator, 'userActivation', {value:{isActive:false}});
        }""")
        p.click('[data-photo-share-action="prepare"]')
        p.wait_for_selector('[data-photo-share-action="send"]')
        self.assertEqual(p.evaluate("shared.length"), 0)
        p.click('[data-photo-share-action="send"]')
        self.assertEqual(p.evaluate("[exportsMade,shared]"), [1, [["files"]]])

    def test_nav_share_uses_only_gallery_link(self):
        p, stable = self.display("story", 320, signed_in=True)
        self.fits(p, "[data-nav-share]")
        p.click("[data-nav-share]")
        self.fits(p, "[data-gallery-panel]")
        p.click("[data-copy-gallery]")
        self.assertEqual(p.evaluate("copied"), [stable])
        p.click("[data-toggle-qr]")
        self.assertEqual(p.get_attribute("[data-toggle-qr]", "aria-expanded"), "true")
        p.keyboard.press("Escape")
        self.assertTrue(p.locator("[data-nav-share]").evaluate("el=>document.activeElement===el"))
        restricted, _ = self.display("story", 320, share=False)
        self.assertEqual(restricted.locator("[data-nav-share]").count(), 0)

    def test_dismissed_panel_does_not_launch_delayed_share(self):
        p, _ = self.display("standard_filterable", 390, target="4")
        p.evaluate("""() => {
          const original = window.fetch;
          window.fetch = (url, ...args) => String(url).endsWith('/share-photo/')
            ? new Promise(resolve => {window.finishExport = () => resolve(original(url,...args));})
            : original(url,...args);
        }""")
        p.click("[data-viewer-share]")
        self.assertFalse(p.evaluate("Boolean(window.finishExport)"))
        p.click('[data-photo-share-action="prepare"]')
        p.keyboard.press("Escape")
        p.wait_for_selector("[data-photo-panel]", state="hidden")
        p.evaluate("finishExport()")
        p.wait_for_function("document.querySelector('.lp-viewer').dataset.photoShareState === 'ready'")
        self.assertEqual(p.evaluate("shared.length"), 0)
        p.click("[data-viewer-share]")
        p.click('[data-photo-share-action="send"]')
        self.assertEqual(p.evaluate("shared"), [["files"]])

    def test_responsive_cover_and_qr_layout(self):
        for design in ("standard_filterable", "story", "masonry", "cinematic"):
            p, _ = self.display(design, 1440)
            for width, filename in ((1440, "desktop.jpg"), (320, "mobile.jpg")):
                p.set_viewport_size({"width": width, "height": 760})
                p.wait_for_function("""filename => Array.from(document.querySelectorAll(
                    '[data-gallery-cover-zoom]')).some(el => el.clientWidth &&
                    getComputedStyle(el).backgroundImage.includes(filename))""", arg=filename)
            p.click("[data-nav-share]")
            for width in (320, 390, 1440):
                p.set_viewport_size({"width": width, "height": 800})
                self.fits(p, "[data-link-card]")
                cover, title, link = [p.locator(selector).bounding_box() for selector in
                                      ("[data-card-image]", "[data-card-title]", "[data-link-card] input")]
                self.assertLessEqual(cover["y"] + cover["height"], title["y"])
                self.assertLessEqual(title["y"] + title["height"], link["y"])
            p.set_viewport_size({"width": 320, "height": 760})
            p.click("[data-toggle-qr]")
            self.fits(p, "#lp-share-qr")
            png, svg = p.locator("#lp-share-qr a").all()
            self.assertAlmostEqual(png.bounding_box()["width"], svg.bounding_box()["width"], delta=1)
            self.assertEqual(png.get_attribute("download"), "gallery-qr.png")
            self.assertEqual(svg.get_attribute("download"), "gallery-qr.svg")
            p.close()

    def test_mobile_search_stays_below_toolbar_with_one_clear_button(self):
        p, _ = self.display("standard_filterable", 390, matrix=True, semantic=True)
        query = p.get_by_role("searchbox", name="What would you like to find?")
        form = p.locator("[data-semantic-client-form]")
        panel = p.locator("[data-semantic-panel]")
        clear = form.get_by_role("button", name="Clear search")
        url = form.evaluate("el => new URL(el.dataset.searchUrl, location.href).href")
        p.route(url + "*", lambda route: route.fulfill(json={
            "results": [{"photo_id": n, "thumbnail_url": "/frame.jpg"} for n in range(12)]
        }))
        p.locator("[data-semantic-toggle]").click()
        submit = form.locator("[data-semantic-submit]")
        self.assertTrue(submit.is_disabled())
        self.assertTrue(clear.is_hidden())
        self.assertTrue(form.locator(".lp-semantic-client__input-icon").is_visible())
        self.assertTrue(p.locator("[data-semantic-toggle]").is_hidden())
        query.fill(" s ")
        self.assertTrue(submit.is_disabled())
        query.fill("sunset")
        self.assertTrue(submit.is_enabled())
        self.assertEqual(query.get_attribute("type"), "text")
        self.assertEqual(query.get_attribute("enterkeyhint"), "search")
        self.assertTrue(clear.is_visible())
        query.press("Enter")
        panel.locator("li").first.wait_for()
        self.assertEqual(panel.locator("li:visible").count(), 10)
        self.assertEqual(form.get_by_text("×", exact=True).count(), 1)
        for width, height in ((320, 568), (430, 844), (844, 390)):
            p.set_viewport_size({"width": width, "height": height})
            p.evaluate("""() => {
                const bar = document.querySelector('[data-engagement-toolbar]');
                // The two-photo fixture needs enough content to reach the sticky state.
                bar.parentElement.style.paddingBottom = '150vh';
                document.querySelector('#le-engagement').hidden = false;
                bar.scrollIntoView({behavior:'instant'});
                window.scrollBy({top:120, behavior:'instant'});
            }""")
            p.wait_for_function("""() => {
                const nav = document.querySelector('.lp-gallery-nav').getBoundingClientRect();
                const bar = document.querySelector('[data-engagement-toolbar]');
                const box = document.querySelector('[data-semantic-panel]').getBoundingClientRect();
                const dock = document.querySelector('.lp-semantic-client__dock').getBoundingClientRect();
                const edge = getComputedStyle(bar).position === 'sticky' ?
                    Math.max(nav.bottom, bar.getBoundingClientRect().bottom) : nav.bottom;
                return box.top >= edge && box.bottom < dock.top && dock.bottom <= innerHeight;
            }""")
            self.fits(p, "[data-semantic-panel]")
        clear.click()
        self.assertEqual(query.input_value(), "")
        self.assertTrue(panel.is_hidden())
        self.assertTrue(clear.is_hidden())
        self.assertTrue(submit.is_disabled())
        query.press("Escape")
        self.assertTrue(form.is_hidden())
        self.assertTrue(p.locator("[data-semantic-toggle]").is_visible())

    def test_movable_glass_panel(self):
        for name in ("standard_filterable", "story", "masonry", "cinematic", "client_gallery"):
            for preview in (False, True):
                with self.subTest(design=name, preview=preview):
                    p, _ = self.display(name, 1440, matrix=True, preview=preview)
                    panel = p.locator(".lp-glass")
                    grip = panel.locator(".glass-move")
                    toggle = panel.locator(".glass-toggle")
                    grip.wait_for()
                    self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
                    key = panel.locator(".glass-controls").get_attribute("data-glass-key")
                    self.assertRegex(key, r"^[0-9a-f]{32}$")
                    initial = panel.bounding_box()
                    grip.press("ArrowRight")
                    self.assertGreater(panel.bounding_box()["x"], initial["x"])
                    grip.press("Home")
                    toggle.click()
                    self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
                    self.assertFalse(panel.locator(".glass-meta").is_visible())
                    self.assertTrue(panel.locator("h1").is_visible())
                    box = grip.bounding_box()
                    p.mouse.move(box["x"] + 22, box["y"] + 22)
                    p.mouse.down()
                    p.mouse.move(1500, -30, steps=5)
                    p.mouse.up()
                    self.assertGreater(panel.bounding_box()["x"], 700)
                    p.reload()
                    grip.wait_for()
                    self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
                    self.assertGreater(panel.bounding_box()["x"], 700)
                    p.set_viewport_size({"width": 320, "height": 667})
                    toggle.click()
                    self.assertTrue(panel.locator(".glass-meta").is_visible())
                    self.assertTrue(panel.evaluate("""el => {
                        const r = el.getBoundingClientRect(), h = el.parentElement.getBoundingClientRect();
                        return r.left >= h.left - 1 && r.right <= h.right + 1 &&
                               r.top >= h.top - 1 && r.bottom <= h.bottom + 1;
                    }"""))
                    self.assertEqual(panel.locator("[data-glass-share]").count(), int(not preview))
                    p.close()

    def test_responsive_hero_preview_and_album_matrix(self):
        for name in ("standard_filterable", "story", "masonry", "cinematic", "client_gallery"):
            for preview in (False, True):
                p, _ = self.display(name, 390, matrix=True, preview=preview)
                hero = p.locator(".lp-glass")
                toggle = hero.locator(".glass-description button")
                for width in (320, 375, 390, 430, 768, 1024, 1440):
                    with self.subTest(design=name, preview=preview, width=width):
                        p.set_viewport_size({"width": width, "height": 900})
                        p.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                        self.assertTrue(hero.evaluate("""el => {
                          const rect = el.getBoundingClientRect();
                          return rect.left >= 0 && rect.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1;
                        }"""))
                        self.assertEqual(hero.evaluate("el => getComputedStyle(el).backdropFilter"),
                                         "blur(18px) brightness(0.55)")
                        self.assertTrue(hero.locator(".glass-title").is_enabled())
                        self.assertTrue(toggle.is_visible())
                        lines = hero.locator(".glass-description").evaluate(
                            "el => el.offsetHeight / parseFloat(getComputedStyle(el).lineHeight)")
                        self.assertLessEqual(lines, (2 if width < 768 else 4) + .1)
                        self.assertEqual(hero.locator("[data-glass-share]").count(), int(not preview))
                p.set_viewport_size({"width": 375, "height": 844})
                hero.locator(".glass-title").click()
                self.assertEqual(hero.locator("dialog strong").text_content(), "Portraits " * 18)
                p.keyboard.press("Escape")
                toggle.click()
                self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
                self.assertTrue(hero.locator("#gallery-description").text_content().endswith("Final line."))
                toggle.press("Enter")
                self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
                if name == "cinematic":
                    p.locator('[data-open-gallery][data-filter="all"]').first.click()
                albums = p.locator('[data-le-panel="albums"]')
                albums.click()
                self.assertEqual(p.locator("#le-album-list a").count(), 8)
                self.assertTrue(p.locator("#le-album-list").evaluate("el => el.scrollWidth > el.clientWidth"))
                p.locator('[data-le-panel="engagement"]').click()
                self.assertFalse(p.locator("#le-album-list").is_visible())
                self.assertTrue(p.locator("#le-engagement").is_visible())
                self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 376)
                p.close()

    def test_empty_gallery_without_cover(self):
        for design in ("standard_filterable", "story", "masonry", "client_gallery"):
            p, _ = self.display(design, 390, empty=True, cover=False)
            self.fits(p, ".lp-gallery-empty")
            self.assertFalse(p.locator("[data-filter=all]:visible").count())
            self.assertTrue(p.locator("[data-nav-share]").is_visible())
            p.close()

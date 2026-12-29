"""Opt-in browser contract. The share target and control fixture do not contact external apps."""
import os
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright


class PhotoShareBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = sync_playwright().start()
        cls.addClassCleanup(engine.stop)
        cls.browser = engine.chromium.launch(headless=True, executable_path=os.getenv("SS1_BROWSER_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = p = self.browser.new_page(accept_downloads=True)
        self.addCleanup(p.close)
        p.route("https://fixture.invalid/", lambda r: r.fulfill(content_type="text/html", body="""
          <dialog open class="lp-viewer"><input name="csrfmiddlewaretoken" value="test">
          <button data-photo-share-action="prepare">Prepare</button>
          <button data-photo-share-action="send">Send</button>
          <button data-photo-share-action="save">Save</button></dialog>
        """))
        p.goto("https://fixture.invalid/")
        p.evaluate("""() => {
          window.viewer = document.querySelector('dialog');
          window.selectPhoto = (url='/galleries/access/secret/photos/1/share-photo/') =>
            viewer.dispatchEvent(new CustomEvent('lp:photo-selection', {detail:url}));
          window.sent = []; window.calls = []; window.mode = 'available';
          window.fetch = async (url, opts) => {
            calls.push([url, opts.method, opts.headers, opts.cache, opts.redirect]);
            if (mode === 'delay') await new Promise(resolve => window.complete = resolve);
            if (mode === 'denied') return new Response('', {status:403});
            return new Response(new Uint8Array([255,216,255,217]), {
              headers:{'Content-Type':mode==='html'?'text/html':'image/jpeg'}});
          };
          navigator.canShare = data => mode !== 'unsupported' && data.files.length === 1;
          navigator.share = async data => {
            sent.push([Object.keys(data), data.files.length, data.files[0].name,
                       data.files[0].type, navigator.userActivation.isActive]);
            if (mode==='cancel') throw new DOMException('Canceled','AbortError');
            if (mode==='error') throw new DOMException('Denied','NotAllowedError');
          };
        }""")
        p.add_script_tag(path=str(Path(__file__).resolve().parents[2] / "static/js/client_photo_share.js"))
        p.evaluate("selectPhoto()")

    def click(self, action):
        self.page.locator(f'[data-photo-share-action="{action}"]').click()

    def state(self, expected):
        self.page.wait_for_function("target => viewer.dataset.photoShareState === target",
                                    arg=expected, timeout=3000)

    def test_file_only_after_second_gesture(self):
        self.click("prepare")
        self.state("ready")
        self.assertEqual(self.page.evaluate("sent.length"), 0)
        _, method, headers, cache, redirect = self.page.evaluate("calls[0]")
        self.assertEqual((method, headers["X-CSRFToken"], cache, redirect), ("POST", "test", "no-store", "error"))
        self.assertEqual(len(headers["X-Photo-Export"]), 36)
        self.click("send")
        self.assertEqual(self.page.evaluate("sent"), [[["files"], 1, "photo.jpg", "image/jpeg", True]])

    def test_cancel_retry_no_second_export(self):
        self.page.evaluate("mode='cancel'")
        self.click("prepare")
        self.state("ready")
        self.click("send")
        self.state("ready")
        self.page.evaluate("mode='available'")
        self.click("send")
        self.assertEqual(self.page.evaluate("[calls.length, sent.length]"), [1, 2])

    def test_unsupported_explicit_save(self):
        self.page.evaluate("mode='unsupported'")
        self.click("prepare")
        self.state("save")
        self.click("send")
        self.assertEqual(self.page.evaluate("sent.length"), 0)
        with self.page.expect_download(timeout=3000) as result:
            self.click("save")
        self.assertEqual(result.value.suggested_filename, "photo.jpg")
        self.assertEqual(result.value.path().read_bytes(), bytes([255, 216, 255, 217]))

    def test_failure_offers_save_without_reexport(self):
        self.click("prepare")
        self.state("ready")
        self.page.evaluate("mode='error'")
        self.click("send")
        self.state("save")
        self.assertEqual(self.page.evaluate("calls.length"), 1)

    def test_selection_change_discards_delayed_export(self):
        self.page.evaluate("mode='delay'")
        self.click("prepare")
        self.click("prepare")
        self.page.evaluate("selectPhoto('/galleries/access/secret/photos/2/share-photo/'); complete()")
        self.state("idle")
        self.click("send")
        self.assertEqual(self.page.evaluate("[calls.length, sent.length]"), [1, 0])

    def test_close_and_unsafe_destinations(self):
        self.click("prepare")
        self.state("ready")
        self.page.evaluate("viewer.close()")
        self.page.wait_for_function("viewer.dataset.photoShareState === 'unavailable'", timeout=3000)
        self.page.evaluate("viewer.showModal(); selectPhoto('https://other.invalid/share-photo/')")
        self.click("prepare")
        self.state("unavailable")
        self.click("send")
        self.assertEqual(self.page.evaluate("[calls.length, sent.length]"), [1, 0])

    def test_denied_and_html_responses_cannot_be_shared(self):
        for mode in ("denied", "html"):
            self.page.evaluate("m => {mode=m; selectPhoto()}", mode)
            self.click("prepare")
            self.state("blocked")
            self.click("send")
        self.assertEqual(self.page.evaluate("sent.length"), 0)

    def test_no_native_api_or_file_constructor(self):
        self.page.evaluate("window.File=undefined; navigator.share=undefined; navigator.canShare=undefined")
        self.click("prepare")
        self.state("save")
        with self.page.expect_download(timeout=3000) as result:
            self.click("save")
        self.assertEqual(result.value.suggested_filename, "photo.jpg")
        self.assertEqual(self.page.evaluate("sent.length"), 0)

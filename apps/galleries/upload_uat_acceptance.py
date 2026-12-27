"""Run with config.settings_test and Chromium. No real storage provider or broker."""
from contextlib import closing
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from PIL import Image
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, override_settings
from django.urls import reverse

from apps.billing.models import Plan, PlanAllowance
from apps.internal_ops.iw3_fixtures import assert_test_database
from apps.internal_ops.models import Department
from .deletion_test_fixtures import DeletionFixtures
from .derivative_dispatch import enqueue_after_commit
from .derivatives import generate_photo_derivatives
from .media_delivery import signed_media_url
from .models import GalleryPhoto


class DispatchTests(SimpleTestCase):
    @patch("apps.galleries.derivative_dispatch.transaction.on_commit", side_effect=lambda fn, **kw: fn())
    @patch("apps.galleries.derivative_dispatch._worker.submit")
    def test_only_local_isolated_uat_uses_worker(self, submit, commit):
        task = Mock()
        with self.settings(GALLERY_UAT_ISOLATED=True, DEBUG=True, GALLERY_STORAGE_BACKEND="local"):
            enqueue_after_commit(task, 1)
            task.delay.assert_called_once_with(1)
            with self.settings(SETTINGS_MODULE="config.settings_gallery_uat"):
                enqueue_after_commit(task, 2)
                with self.settings(GALLERY_STORAGE_BACKEND="b2"):
                    enqueue_after_commit(task, 3)
            with self.settings(SETTINGS_MODULE="config.settings_gallery_uat_delete"):
                enqueue_after_commit(task, 4)
                with self.settings(GALLERY_UAT_ISOLATED=False):
                    enqueue_after_commit(task, 5)
                with self.settings(DEBUG=False):
                    enqueue_after_commit(task, 6)
                with self.settings(GALLERY_STORAGE_BACKEND="b2"):
                    enqueue_after_commit(task, 7)
        self.assertEqual(submit.call_count, 2)
        self.assertEqual([c.args[1:] for c in submit.call_args_list], [(task, 2), (task, 4)])
        self.assertEqual([c.args for c in task.delay.call_args_list], [(1,), (3,), (5,), (6,), (7,)])
        self.assertTrue(all(call.kwargs["robust"] for call in commit.call_args_list))


@override_settings(GALLERY_STORAGE_BACKEND="local", GALLERY_STORAGE_ENVIRONMENT="dev",
                   GALLERY_UAT_ISOLATED=True, DEBUG=True, ROOT_URLCONF="config.urls_gallery_uat",
                   MEDIA_DELIVERY_BASE_URL="/_gallery-uat", MEDIA_SIGNING_SECRET="test-only",
                   MEDIA_SIGNED_URL_TTL=300, CSRF_COOKIE_NAME="lp_gallery_uat_csrf")
class LocalQueueTests(DeletionFixtures, StaticLiveServerTestCase):
    def setUp(self):
        assert_test_database()
        # Live-server tests flush migration data between cases. Restore the Free
        # storage allowance before the studio and its subscription are created.
        plan, _ = Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        self.allowance, _ = PlanAllowance.objects.get_or_create(
            plan=plan, key="storage_bytes",
            defaults={"label": "Storage", "limit_type": PlanAllowance.LimitType.NUMERIC,
                      "value": 5 * 1024**3, "unit": "bytes"},
        )
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        super().setUp()
        studio = self.gallery.photographer
        studio.onboarding_completed = True
        studio.save()
        self.client.force_login(self.studio)
        self.queue = reverse("photographer_workspace:gallery_upload_queue")

    @override_settings(GALLERY_STORAGE_BACKEND="b2", GALLERY_UAT_ISOLATED=False)
    def test_b2_retains_multipart(self):
        response = self.client.get(self.queue)
        self.assertContains(response, 'data-upload-transport="multipart"')
        self.assertContains(response, 'data-multipart-init-url=')
        self.assertNotContains(response, 'data-upload-transport="local"')

    def test_local_queue_enforces_free_storage_limit(self):
        buffer = BytesIO()
        Image.new("RGB", (32, 32), "blue").save(buffer, "JPEG")
        self.allowance.value = len(buffer.getvalue()) - 1
        self.allowance.save(update_fields=["value"])
        upload = SimpleUploadedFile("portrait.jpg", buffer.getvalue(), content_type="image/jpeg")
        response = self.client.post(self.queue, {"gallery": self.gallery.pk, "files": upload})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["errors"][0]["error"], "Not enough storage to upload these files.")
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (0, 0))
        self.assertFalse(self.gallery.photos.exists())

    def test_upload_queue_and_private_preview(self):
        from playwright.sync_api import sync_playwright
        buffer = BytesIO()
        Image.new("RGB", (32, 32), "blue").save(buffer, "JPEG")
        field = GalleryPhoto._meta.get_field("file")
        with TemporaryDirectory() as root, self.settings(PRIVATE_MEDIA_ROOT=root), \
                patch.object(field, "storage", FileSystemStorage(location=root)), \
                patch("apps.galleries.tasks.generate_gallery_photo_derivatives.delay"), \
                patch("apps.dashboard.views.initiate_multipart") as initiate:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                ctx = browser.new_context()
                ctx.add_cookies([{"name": settings.SESSION_COOKIE_NAME, "url": self.live_server_url,
                                  "value": self.client.cookies[settings.SESSION_COOKIE_NAME].value}])
                ctx.route("**/*", lambda route: route.continue_()
                          if route.request.url.startswith(self.live_server_url + "/") else route.abort())
                page = ctx.new_page()
                posts, errors = [], []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
                url = self.live_server_url + self.queue
                self.assertEqual(page.goto(url + "?gallery=" + str(self.gallery.pk)).status, 200)
                self.assertEqual(page.locator("[data-upload-page]").get_attribute("data-upload-transport"), "local")
                page.locator("[data-upload-input]").set_input_files([
                    {"name": "portrait.jpg", "mimeType": "image/jpeg", "buffer": buffer.getvalue()},
                    {"name": "invalid.jpg", "mimeType": "image/jpeg", "buffer": b"invalid"},
                ])
                page.locator('[data-upload-list] [data-status="completed"]').first.wait_for(state="attached")
                page.get_by_text("The file is not a valid image.", exact=True).first.wait_for(state="attached")
                self.assertEqual([p for p in posts if "/galleries/upload" in p], [url, url])
                self.assertEqual(errors, [])
                browser.close()
            initiate.assert_not_called()
            self.gallery.refresh_from_db()
            self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (1, len(buffer.getvalue())))
            photo = self.gallery.photos.get()
            self.assertIn("/originals/", photo.file.name)
            self.assertTrue(generate_photo_derivatives(photo))
            path = signed_media_url(photo.file.name, variant="thumbnail")
            client = Client()
            with closing(client.get(path)) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "image/webp")
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(Image.open(BytesIO(b"".join(response.streaming_content))).format, "WEBP")
            for invalid in (path.split("?")[0], path + "&variant=original", path.replace("thumbnail", "preview"),
                            signed_media_url(photo.file.name, now=1, variant="thumbnail"),
                            signed_media_url(photo.file.name, variant="original")):
                self.assertEqual(client.get(invalid).status_code, 404)
            self.assertEqual(client.get(path, REMOTE_ADDR="192.0.2.8").status_code, 404)

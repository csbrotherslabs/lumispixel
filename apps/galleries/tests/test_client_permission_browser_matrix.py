import io
from concurrent.futures import ThreadPoolExecutor

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connections
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from apps.accounts.models import PhotographerProfile, User
from apps.galleries.models import (
    AccessToken,
    Gallery,
    GalleryInvitation,
    GalleryPermission,
    GalleryPhoto,
    GallerySettings,
)


@override_settings(
    GALLERY_STORAGE_BACKEND="local",
    MEDIA_SIGNING_SECRET="client-permission-browser-test-signing-secret",
)
class ClientPermissionBrowserMatrixTests(StaticLiveServerTestCase):
    """Browser-visible controls and direct authorization must agree for client permissions."""

    serialized_rollback = True

    def setUp(self):
        from apps.galleries.photo_test_storage import isolate_photo_storage
        isolate_photo_storage(self)
        user = User.objects.create_user(
            email="browser-matrix-owner@example.com",
            password="BrowserMatrix!123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
            email_verified=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.owner = PhotographerProfile.objects.create(
            user=user,
            slug="browser-matrix-owner",
            onboarding_completed=True,
        )
        self.gallery = Gallery.objects.create(
            photographer=self.owner,
            name="Browser Permission Matrix",
            slug="browser-permission-matrix",
            status=Gallery.Status.PUBLISHED,
            visibility=Gallery.Visibility.PRIVATE,
            design_template=Gallery.DesignTemplate.KIMONO_STANDARD_FILTERABLE,
        )
        self.permissions = GalleryPermission.objects.create(
            gallery=self.gallery,
            view_gallery=True,
            download_images=True,
            download_originals=True,
            favorite_photos=True,
            comment=True,
            share_gallery=True,
        )
        GallerySettings.objects.create(gallery=self.gallery, gallery_url=self.gallery.slug)
        image_bytes = self._jpeg()
        self.photo = GalleryPhoto.objects.create(
            gallery=self.gallery,
            photographer=self.owner,
            file=SimpleUploadedFile("matrix.jpg", image_bytes, content_type="image/jpeg"),
            original_name="matrix.jpg",
            file_size=len(image_bytes),
            status=GalleryPhoto.Status.COMPLETED,
            is_visible=True,
        )
        self.invitation = GalleryInvitation.objects.create(
            gallery=self.gallery,
            client_name="Matrix Client",
            email="matrix-client@example.com",
            status=GalleryInvitation.Status.PENDING,
        )
        _, self.raw_token = AccessToken.issue(self.invitation)
        self.gallery_path = reverse("galleries:client_gallery_access", args=[self.raw_token])
        self.favorite_path = reverse("galleries:client_gallery_favorite", args=[self.raw_token, self.photo.pk])
        self.comment_path = reverse("galleries:client_gallery_comment", args=[self.raw_token, self.photo.pk])
        self.download_path = reverse("galleries:client_gallery_download", args=[self.raw_token, self.photo.pk])
        self.original_path = reverse("galleries:client_gallery_download_original", args=[self.raw_token, self.photo.pk])
        self.zip_path = reverse("galleries:client_gallery_download_all", args=[self.raw_token])
        self.share_path = reverse("galleries:client_gallery_share", args=[self.raw_token])

        recipient = User.objects.create_user(email=self.invitation.email, email_verified=True)
        self.client.force_login(recipient)
        client_cookie = self.client.cookies['sessionid'].value
        self._playwright = sync_playwright().start()
        self.browser = self._playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(accept_downloads=True)
        self.context.add_cookies([{'name': 'sessionid', 'value': client_cookie, 'url': self.live_server_url}])
        self.context.route(
            "https://media-dev.lumispixel.com/**",
            lambda route: route.fulfill(
                status=200,
                content_type="image/jpeg",
                body=image_bytes,
            ),
        )
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()
        self.browser.close()
        self._playwright.stop()

    def _db(self, operation):
        """Run synchronous Django ORM work outside Playwright's asyncio context."""
        def execute():
            close_old_connections()
            try:
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(execute).result()

    def _jpeg(self):
        buffer = io.BytesIO()
        Image.new("RGB", (16, 16), (90, 120, 150)).save(buffer, format="JPEG")
        return buffer.getvalue()

    def _save_permission(self, field, value):
        permission_id = self.permissions.pk
        self._db(lambda: GalleryPermission.objects.filter(pk=permission_id).update(**{field: value}))
        setattr(self.permissions, field, value)

    def _open_gallery(self):
        response = self.page.goto(self.live_server_url + self.gallery_path)
        self.page.wait_for_load_state("networkidle")
        return response

    def _open_photo_viewer(self):
        photo = self.page.locator(f"#photo-{self.photo.pk}")
        photo.hover(position={"x": 5, "y": 5})
        expect(photo.locator(".lp-photo-actions")).to_have_css("opacity", "1")
        photo.get_by_role("button", name="View photo full screen", exact=True).click()
        viewer = self.page.get_by_role("dialog", name="Photo viewer", exact=True)
        expect(viewer).to_be_visible()
        return viewer

    def _open_download_menu(self, viewer):
        group = viewer.locator("[data-viewer-download-group]")
        expect(group).to_be_visible()
        menu = group.locator(".lp-viewer-download-menu")
        menu.locator("summary").click()
        expect(menu).to_have_attribute("open", "")

    def _api_status(self, method, path, data=None):
        url = self.live_server_url + path
        if method == "get":
            return self.context.request.get(url).status
        csrf_cookie = next(
            (cookie for cookie in self.context.cookies() if cookie["name"] == "csrftoken"),
            None,
        )
        headers = {"X-CSRFToken": csrf_cookie["value"]} if csrf_cookie else {}
        return self.context.request.post(url, form=data or {}, headers=headers).status

    def test_all_enabled_permissions_expose_client_controls(self):
        self._open_gallery()
        photo = self.page.locator(f"#photo-{self.photo.pk}")
        self.assertTrue(photo.locator("[data-favorite-form]").is_visible())
        self.assertTrue(photo.locator("[data-comment-toggle]").is_visible())
        self.assertTrue(photo.locator('a[href*="/download/"]').first.is_visible())
        # The compact card exposes Original downloads in the shared viewer.
        expect(photo.locator('a[href*="/download-original/"]')).to_be_hidden()
        viewer = self._open_photo_viewer()
        self._open_download_menu(viewer)
        original = viewer.locator("[data-viewer-original]")
        expect(original).to_be_visible()
        expect(original).to_have_attribute("href", self.live_server_url + self.original_path)
        with self.page.expect_download() as download_info:
            original.click()
        self.assertEqual(download_info.value.suggested_filename, "matrix.jpg")
        self.assertIsNone(download_info.value.failure())
        viewer.get_by_role("button", name="Close full view", exact=True).click()
        expect(viewer).not_to_be_visible()
        self.page.get_by_label("More gallery actions").click()
        bulk = self.page.get_by_role("link", name="Download gallery", exact=True)
        expect(bulk).to_be_visible()
        expect(bulk).to_have_attribute("href", self.zip_path)
        self.assertTrue(self.page.locator("[data-client-qr-open]").first.is_visible())

    def test_each_disabled_permission_hides_its_control_and_blocks_direct_endpoint(self):
        cases = (
            ("favorite_photos", "[data-favorite-form]", "post", self.favorite_path, {}),
            ("comment", "[data-comment-toggle]", "post", self.comment_path, {"comment": "blocked"}),
            ("share_gallery", "[data-client-qr-open]", "post", self.share_path, {}),
        )
        for field, selector, method, path, data in cases:
            with self.subTest(permission=field):
                self._save_permission(field, False)
                self._open_gallery()
                self.assertEqual(self.page.locator(selector).count(), 0)
                self.assertEqual(self._api_status(method, path, data), 403)
                self._save_permission(field, True)

    def test_download_images_off_hides_all_download_controls_and_blocks_endpoints(self):
        self._save_permission("download_images", False)
        self._open_gallery()
        self.assertEqual(self.page.locator("[data-photo-download]").count(), 0)
        self.assertEqual(self.page.get_by_text("Download Gallery", exact=False).count(), 0)
        viewer = self._open_photo_viewer()
        # A closed menu alone is not evidence of denied download permission.
        expect(viewer.locator("[data-viewer-download-group]")).to_be_hidden()
        expect(viewer.locator("[data-viewer-download]")).to_have_attribute("hidden", "")
        expect(viewer.locator("[data-viewer-original]")).to_have_attribute("hidden", "")
        viewer.get_by_role("button", name="Close full view", exact=True).click()
        self.assertEqual(self._api_status("get", self.download_path), 403)
        self.assertEqual(self._api_status("get", self.original_path), 403)
        self.assertEqual(self._api_status("get", self.zip_path), 403)

    def test_download_originals_off_only_hides_and_blocks_original_download(self):
        self._save_permission("download_originals", False)
        self._open_gallery()
        photo = self.page.locator(f"#photo-{self.photo.pk}")
        self.assertEqual(photo.locator('a[href*="/download-original/"]').count(), 0)
        self.assertTrue(photo.locator('a[href*="/download/"]').first.is_visible())
        viewer = self._open_photo_viewer()
        self._open_download_menu(viewer)
        expect(viewer.locator("[data-viewer-original]")).to_be_hidden()
        expect(viewer.locator("[data-viewer-original]")).to_have_attribute("hidden", "")
        expect(viewer.locator("[data-viewer-download]")).to_be_visible()
        viewer.get_by_role("button", name="Close full view", exact=True).click()
        self.assertEqual(self._api_status("get", self.original_path), 403)
        self.assertEqual(self._api_status("get", self.download_path), 200)

    def test_view_gallery_off_blocks_page_and_every_client_capability(self):
        self._open_gallery()
        self._save_permission("view_gallery", False)
        response = self._open_gallery()
        self.assertEqual(response.status, 404)
        checks = (
            ("get", self.download_path, None),
            ("get", self.original_path, None),
            ("get", self.zip_path, None),
            ("post", self.favorite_path, {}),
            ("post", self.comment_path, {"comment": "blocked"}),
            ("post", self.share_path, {}),
        )
        for method, path, data in checks:
            with self.subTest(path=path):
                self.assertEqual(self._api_status(method, path, data), 404)

    def test_download_expiration_hides_controls_and_blocks_direct_downloads(self):
        from django.utils import timezone

        permission_id = self.permissions.pk
        expires_at = timezone.now() - timezone.timedelta(minutes=1)
        self._db(
            lambda: GalleryPermission.objects.filter(pk=permission_id).update(
                download_expires_at=expires_at
            )
        )
        self._open_gallery()
        self.assertEqual(self.page.locator("[data-photo-download]").count(), 0)
        self.assertEqual(self.page.get_by_text("Download Gallery", exact=False).count(), 0)
        viewer = self._open_photo_viewer()
        # A closed menu alone is not evidence of denied download permission.
        expect(viewer.locator("[data-viewer-download-group]")).to_be_hidden()
        expect(viewer.locator("[data-viewer-download]")).to_have_attribute("hidden", "")
        expect(viewer.locator("[data-viewer-original]")).to_have_attribute("hidden", "")
        viewer.get_by_role("button", name="Close full view", exact=True).click()
        self.assertEqual(self._api_status("get", self.download_path), 403)
        self.assertEqual(self._api_status("get", self.original_path), 403)
        self.assertEqual(self._api_status("get", self.zip_path), 403)

    def test_revoked_token_blocks_page_and_direct_capabilities(self):
        from django.utils import timezone

        self._open_gallery()
        token_hash = AccessToken.digest(self.raw_token)
        revoked_at = timezone.now()
        self._db(
            lambda: AccessToken.objects.filter(token_hash=token_hash).update(
                revoked_at=revoked_at
            )
        )
        response = self._open_gallery()
        self.assertEqual(response.status, 404)
        for method, path, data in (
            ("get", self.download_path, None),
            ("get", self.original_path, None),
            ("get", self.zip_path, None),
            ("post", self.favorite_path, {}),
            ("post", self.comment_path, {"comment": "blocked"}),
            ("post", self.share_path, {}),
        ):
            with self.subTest(path=path):
                self.assertEqual(self._api_status(method, path, data), 404)

import io
import re
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import urlsplit

from django.core import mail
from django.core.files.base import ContentFile
from django.db import close_old_connections, connections
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from apps.accounts.models import PhotographerProfile, User
from apps.notifications.email_delivery import deliver_email
from apps.notifications.models import EmailDelivery
from apps.galleries.models import (
    Gallery, GalleryAnalyticsEvent, GalleryInvitation, GalleryPhoto, GalleryPhotoComment,
)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    TRANSACTIONAL_EMAIL_TRANSPORT="smtp",
    PUBLIC_BASE_URL="https://lumispixel.example",
    GALLERY_STORAGE_BACKEND="local",
    B2_MULTIPART_MIN_PART_BYTES=5 * 1024 * 1024,
    MEDIA_SIGNING_SECRET="p3-e2e-media-signing-secret-not-production",
)
class PhotographerClientDeliveryGoldenPathTests(StaticLiveServerTestCase):
    """Browser-level smoke test for the revenue-critical gallery delivery lifecycle."""

    serialized_rollback = True

    def setUp(self):
        self.user = User.objects.create_user(
            email="golden-photographer@example.com",
            password="GoldenPath!123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
            email_verified=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.profile = PhotographerProfile.objects.create(
            user=self.user,
            slug="golden-photographer",
            onboarding_completed=True,
        )
        self.upload_bytes = self._jpeg()
        self.storage_patchers = [
            patch("apps.dashboard.views.initiate_multipart", return_value="e2e-provider-upload"),
            patch("apps.dashboard.views.sign_part", return_value=self.live_server_url + "/__e2e-upload-part"),
            patch("apps.dashboard.views.complete_multipart", return_value=None),
            patch(
                "apps.dashboard.views.get_multipart_object_stream",
                side_effect=lambda **_: io.BytesIO(self.upload_bytes),
            ),
            patch("apps.dashboard.views.delete_multipart_object", return_value=None),
        ]
        for patcher in self.storage_patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

        self._playwright = sync_playwright().start()
        self.browser = self._playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(accept_downloads=True)
        self.context.route(
            "**/__e2e-upload-part",
            lambda route: route.fulfill(
                status=200,
                headers={
                    "etag": '"e2e-etag"',
                    "access-control-expose-headers": "ETag",
                    "content-length": "0",
                },
                body="",
            ),
        )
        self.page = self.context.new_page()
        self.browser_errors = []
        self.page.on("pageerror", lambda exc: self.browser_errors.append(f"pageerror: {exc}"))
        self.page.on(
            "console",
            lambda msg: self.browser_errors.append(f"console {msg.type}: {msg.text}")
            if msg.type == "error" else None,
        )

    def tearDown(self):
        self.context.close()
        self.browser.close()
        self._playwright.stop()

    def _db(self, operation):
        def execute():
            close_old_connections()
            try:
                return operation()
            finally:
                # Django's close_old_connections() deliberately leaves healthy
                # connections open. These short-lived executor threads must close
                # their own PostgreSQL sessions or LiveServerTestCase teardown can
                # be unable to drop the test database.
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(execute).result()

    def _jpeg(self):
        buffer = io.BytesIO()
        Image.effect_noise((2600, 2600), 100).convert("RGB").save(
            buffer, format="JPEG", quality=95
        )
        return buffer.getvalue()

    def _materialize_local_upload(self, photo_id):
        photo = GalleryPhoto.objects.get(pk=photo_id)
        storage = photo.file.storage
        name = photo.file.name
        if storage.exists(name):
            storage.delete(name)
        saved_name = storage.save(name, ContentFile(self.upload_bytes))
        if saved_name != name:
            storage.delete(saved_name)
            raise AssertionError(
                f"CI storage changed multipart object key from {name!r} to {saved_name!r}."
            )

    def _login(self):
        self.page.goto(self.live_server_url + reverse("accounts:login"))
        login_email = self.page.locator("#id_email")
        login_form = login_email.locator("xpath=ancestor::form[1]")
        login_email.fill(self.user.email)
        login_form.locator('input[name="password"]').fill("GoldenPath!123")
        login_form.get_by_role("button", name=re.compile("sign in|log in", re.I)).click()
        self.page.wait_for_load_state("networkidle")

    def test_photographer_to_client_delivery_golden_path(self):
        self._login()
        self.page.goto(self.live_server_url + reverse("photographer_workspace:create_gallery"))
        self.page.locator('input[name="name"]').fill("Golden Delivery")
        self.page.locator('select[name="status"]').select_option("draft")
        self.page.locator('select[name="visibility"]').select_option("private")
        expect(self.page.get_by_role("button", name="Create Gallery", exact=True)).to_have_count(2)
        # Both controls submit the same form. Exercise the bottom action without
        # relying on document order or an ambiguous page-wide locator.
        self.page.get_by_role("group", name="Create gallery actions").get_by_role(
            "button", name="Create Gallery", exact=True,
        ).click()
        self.page.wait_for_load_state("networkidle")
        gallery_id = self._db(
            lambda: Gallery.objects.values_list("pk", flat=True).get(
                photographer_id=self.profile.pk, name="Golden Delivery"
            )
        )
        self.assertIn(f"/galleries/{gallery_id}/", self.page.url)

        upload_url = self.live_server_url + reverse("photographer_workspace:gallery_upload_queue") + f"?gallery={gallery_id}"
        self.page.goto(upload_url)
        self.page.wait_for_load_state("networkidle")
        upload_input = self.page.locator("[data-upload-input]")
        upload_input.wait_for(state="attached")
        self.assertTrue(upload_input.is_enabled())
        upload_responses = []
        self.page.on(
            "response",
            lambda response: upload_responses.append(f"{response.status} {response.url}")
            if "/multipart/" in response.url or "__e2e-upload-part" in response.url else None,
        )
        upload_input.set_input_files({"name": "golden.jpg", "mimeType": "image/jpeg", "buffer": self.upload_bytes})
        terminal_row = self.page.locator(
            '[data-upload-list] [data-local-upload][data-status="completed"], '
            '[data-upload-list] [data-local-upload][data-status="failed"]'
        )
        try:
            terminal_row.wait_for(state="visible", timeout=15000)
        except Exception as exc:
            current_row = self.page.locator('[data-upload-list] [data-local-upload]').first
            row_status = current_row.get_attribute("data-status") if current_row.count() else "missing"
            row_text = current_row.inner_text() if current_row.count() else "no local upload row"
            self.fail(
                "Direct multipart upload never reached a terminal state. "
                f"row_status={row_status!r}; row={row_text!r}; responses={upload_responses!r}; "
                f"browser_errors={self.browser_errors!r}; playwright={exc}"
            )
        status = terminal_row.get_attribute("data-status")
        state_title = terminal_row.locator(".lp-file-state strong").inner_text()
        state_detail = terminal_row.locator(".lp-file-state span").inner_text()
        self.assertEqual(
            status, "completed",
            f"Direct multipart browser upload failed: {state_title}: {state_detail}; "
            f"responses={upload_responses!r}; browser_errors={self.browser_errors!r}",
        )
        self.assertEqual(state_title, "Uploaded")
        photo_id = self._db(
            lambda: GalleryPhoto.objects.values_list("pk", flat=True).get(
                gallery_id=gallery_id, original_name="golden.jpg"
            )
        )
        self._db(lambda: self._materialize_local_upload(photo_id))

        workspace_url = self.live_server_url + reverse("photographer_workspace:gallery_workspace", args=[gallery_id])
        self.page.goto(workspace_url)
        actions_menu = self.page.locator("details.lp-gw-actions-menu")
        actions_menu.locator("summary").click()
        publish_button = actions_menu.get_by_role("menuitem", name="Publish")
        expect(publish_button).to_be_visible()
        publish_button.click()
        self.page.wait_for_load_state("networkidle")
        self.assertEqual(
            self._db(lambda: Gallery.objects.values_list("status", flat=True).get(pk=gallery_id)),
            Gallery.Status.PUBLISHED,
        )

        self.page.goto(workspace_url + "?tab=client-access")
        access_form = self.page.locator("#client-access-settings")
        private = self.page.locator('input[form="client-access-settings"][name="visibility"][value="private"]')
        private.locator("..").click()
        expect(private).to_be_checked()
        expect(access_form.locator('input[name="view_gallery"]')).to_have_count(0)
        permissions = ("download_images", "favorite_photos", "comment")
        for permission in permissions:
            checkbox = access_form.locator(f'input[name="{permission}"]')
            if not checkbox.is_checked():
                checkbox.locator("..").click()
            expect(checkbox).to_be_checked()
        self.page.locator(".ca-save").get_by_role("button", name="Save changes").click()
        self.page.wait_for_load_state("networkidle")
        self.assertTrue(self._db(lambda: Gallery.objects.filter(
            pk=gallery_id, visibility="private", permissions__view_gallery=True,
            **{f"permissions__{name}": True for name in permissions},
        ).exists()))

        dialog = self.page.get_by_role("dialog", name="Invite client", exact=True)
        expect(dialog).to_be_hidden()
        self.page.get_by_role("link", name="Invite client").click()
        expect(dialog).to_be_visible()
        invite = dialog.get_by_role("form", name="Invite by email")
        expect(invite).to_be_visible()
        invite.get_by_label("Client name").fill("Golden Client")
        invite.get_by_label("Email address").fill("golden-client@example.com")
        # Exercise the browser request and durable outbox, then execute the
        # real delivery service deterministically without a running Celery broker.
        with patch("apps.notifications.tasks.deliver_transactional_email.delay") as enqueue:
            invite.get_by_role("button", name="Invite by email").click()
            self.page.wait_for_load_state("networkidle")
        self.assertFalse(mail.outbox)
        invitation_id = self._db(
            lambda: GalleryInvitation.objects.values_list("pk", flat=True).get(
                gallery_id=gallery_id, email="golden-client@example.com"
            )
        )

        def deliver_invitation():
            delivery = EmailDelivery.objects.get(
                lifecycle_kind="gallery.invite",
                lifecycle_context__invitation_id=invitation_id,
            )
            self.assertEqual(delivery.status, EmailDelivery.Status.PENDING)
            self.assertEqual(delivery.recipients, ["golden-client@example.com"])
            self.assertTrue(delivery.sensitive)
            self.assertTrue(delivery.encrypted_payload)
            enqueue.assert_called_once_with(delivery.pk)
            self.assertTrue(deliver_email(delivery.pk))
            delivery.refresh_from_db()
            self.assertEqual(delivery.status, EmailDelivery.Status.SENT)

        self._db(deliver_invitation)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["golden-client@example.com"])
        match = re.search(r"https?://[^\s]+/access/[^\s]+/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        self.assertEqual(urlsplit(match.group(0)).netloc, "lumispixel.example")
        client_url = self.live_server_url + urlsplit(match.group(0)).path

        def sign_in_recipient():
            recipient, _ = User.objects.get_or_create(email="golden-client@example.com", defaults={"email_verified": True})
            self.client.force_login(recipient)
            return self.client.cookies['sessionid'].value
        client_cookie = self._db(sign_in_recipient)
        client_context = self.browser.new_context(accept_downloads=True)
        client_page = client_context.new_page()
        client_errors = []
        viewer_assets = []
        client_page.on("pageerror", lambda exc: client_errors.append(str(exc)))
        client_page.on(
            "response",
            lambda response: viewer_assets.append((response.status, response.url))
            if "/static/js/client_photo_viewer.js" in response.url else None,
        )
        client_page.goto(client_url)
        self.assertIn('/login/', client_page.url)
        client_context.add_cookies([{'name': 'sessionid', 'value': client_cookie, 'url': self.live_server_url}])
        client_page.goto(client_url)
        client_page.wait_for_load_state("networkidle")
        self.assertIn("Golden Delivery", client_page.content())
        photo = client_page.locator(f"#photo-{photo_id}")
        photo.hover(position={"x": 5, "y": 5})
        expect(photo.locator(".lp-photo-actions")).to_have_css("opacity", "1")
        photo.locator(f'form[action*="/photos/{photo_id}/favorite/"] button').first.click()
        expect(photo.locator("[data-favorite-count]")).to_have_text("1")

        photo.hover(position={"x": 5, "y": 5})
        expect(photo.locator(".lp-photo-actions")).to_have_css("opacity", "1")
        comment_toggle = photo.locator("[data-comment-toggle]")
        comment_panel = photo.locator("[data-comment-panel]")
        expect(comment_panel).to_be_hidden()
        # StaticLiveServerTestCase serves the checkout's assets, rather than
        # relying on a potentially stale local collectstatic directory.
        self.assertTrue(
            any(status == 200 for status, _ in viewer_assets),
            f"Photo viewer script not served: {viewer_assets!r}; errors={client_errors!r}",
        )
        comment_toggle.click()
        viewer = client_page.get_by_role("dialog", name="Photo viewer", exact=True)
        try:
            expect(viewer).to_be_visible()
        except AssertionError as exc:
            self.fail(f"Comment control did not open the shared viewer; "
                      f"client page errors={client_errors!r}; "
                      f"viewer assets={viewer_assets!r}; {exc}")
        comment_panel = viewer.locator("[data-comment-panel]")
        expect(comment_panel).to_be_visible()
        expect(viewer.locator("[data-viewer-comments]")).to_have_attribute("aria-expanded", "true")
        comment_form = comment_panel.locator("[data-comment-form]")
        comment_form.locator('textarea[name="comment"]').fill("This one is perfect.")
        comment_form.locator('button[type="submit"]').click()
        expect(comment_panel.locator("[data-comment-thread]")).to_contain_text("This one is perfect.")
        expect(viewer.locator("[data-viewer-comment-count]")).to_have_text("1")

        # The native size selector is inside a collapsed details element.
        # Open the same download menu a client uses before selecting a size.
        download_menu = viewer.locator(".lp-viewer-download-menu")
        download_menu.locator("summary").click()
        expect(download_menu).to_have_attribute("open", "")
        download_size = viewer.get_by_label("Download size", exact=True)
        expect(download_size).to_be_visible()
        download_size.select_option("medium")
        expect(download_size).to_have_value("medium")
        expect(viewer.locator("[data-viewer-download]")).to_have_attribute("href", re.compile(r"size=medium"))
        with client_page.expect_download() as download_info:
            viewer.locator("[data-viewer-download]").click()
        download = download_info.value
        self.assertEqual(download.suggested_filename, f"photo-{photo_id}-medium.jpg")
        self.assertIsNone(download.failure())
        with Image.open(download.path()) as downloaded_image:
            self.assertEqual(downloaded_image.size, (2048, 2048))
        viewer.get_by_role("button", name="Close full view", exact=True).click()
        expect(viewer).not_to_be_visible()
        restored_panel = photo.locator("[data-comment-panel]")
        expect(restored_panel).to_have_count(1)
        expect(restored_panel).to_be_hidden()
        expect(photo.locator("[data-comment-count]")).to_have_text("1")
        client_context.close()

        self.assertTrue(self._db(lambda: GalleryAnalyticsEvent.objects.filter(
            gallery_id=gallery_id, related_photo_id=photo_id,
            event_type=GalleryAnalyticsEvent.EventType.FAVORITE,
        ).exists()))
        self.assertTrue(self._db(lambda: GalleryPhotoComment.objects.filter(
            gallery_id=gallery_id, photo_id=photo_id, invitation_id=invitation_id,
            body="This one is perfect.",
        ).exists()))
        self.assertTrue(self._db(lambda: GalleryAnalyticsEvent.objects.filter(
            gallery_id=gallery_id, related_photo_id=photo_id,
            event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
        ).exists()))

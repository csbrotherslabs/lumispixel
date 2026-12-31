from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import PhotographerProfile, User
from apps.billing.models import Plan
from .models import (AccessToken, Gallery, GalleryActivity, GalleryAnalyticsEvent,
                     GalleryInvitation, GalleryPermission, GalleryPhoto, GallerySettings)
from .photo_downloads import sharing_copy
from .photo_test_storage import isolate_photo_storage



class ExportFixture:
    def setUp(self):
        isolate_photo_storage(self)
        # TransactionTestCase flushes migration data between tests. Profile creation
        # provisions a subscription through the real billing signal.
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        self.owner = User.objects.create_user(email="studio@example.com", password="testpass")
        studio = PhotographerProfile.objects.create(user=self.owner, slug="export-studio")
        self.gallery = Gallery.objects.create(photographer=studio, name="Private", slug="export",
                                              status="published", visibility="private", published_at=timezone.now())
        self.policy = GalleryPermission.objects.create(gallery=self.gallery, download_images=True,
                                                       share_gallery=False, watermark="none")
        self.config = GallerySettings.objects.create(gallery=self.gallery, gallery_url="export", download_limit=1)
        invitation = GalleryInvitation.objects.create(gallery=self.gallery, email="recipient@example.com",
                                                      client_name="Recipient")
        self.record, raw = AccessToken.issue(invitation)
        recipient, _ = User.objects.get_or_create(email=invitation.email, defaults={"email_verified": True})
        self.recipient = recipient
        self.client.force_login(recipient)
        data = BytesIO()
        exif = Image.Exif()
        exif[270] = "private-source"
        exif[34853] = {1: "N", 2: (1.0, 2.0, 3.0), 3: "E", 4: (4.0, 5.0, 6.0)}
        Image.new("RGB", (3000, 1500), "navy").save(data, "JPEG", exif=exif)
        with Image.open(BytesIO(data.getvalue())) as source:
            self.assertIn(34853, source.getexif())
        self.photo = GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=studio, is_visible=True, status="completed",
            original_name="private.jpg", file_size=data.tell(),
            file=SimpleUploadedFile("private.jpg", data.getvalue(), content_type="image/jpeg"),
        )
        self.endpoint = reverse("galleries:client_gallery_share_photo", args=[raw, self.photo.pk])
        self.owner_endpoint = reverse("galleries:owner_gallery_share_photo", args=[self.gallery.public_id, self.photo.pk])
        self.events = GalleryAnalyticsEvent.objects.filter(gallery=self.gallery, event_type="download")

    def export(self, url=None, operation=None):
        return self.client.post(url or self.endpoint, HTTP_X_PHOTO_EXPORT=str(operation or uuid4()))


# SS1 SITE disables live exports. Exercise the enabled routes only in these test classes.
# The rollback test explicitly overrides this to verify both disabled routes.
@override_settings(GALLERY_STORAGE_BACKEND="local", SOCIAL_PHOTO_EXPORTS_ENABLED=True)
class PhotoSharingTests(ExportFixture, TestCase):
    def test_file_only_no_original_even_if_requested(self):
        response = self.export(self.endpoint + "?size=original")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["X-Downloads-Remaining"], "0")
        self.assertNotIn("private", response["Content-Disposition"])
        with Image.open(BytesIO(b"".join(response.streaming_content))) as photo:
            self.assertEqual(photo.size, (3000, 1500))
            self.assertFalse(photo.getexif())
        self.assertEqual(self.events.get().source, "photo_export")
        self.assertFalse(GalleryAnalyticsEvent.objects.filter(gallery=self.gallery, event_type="share").exists())

    def second_photo(self):
        data = BytesIO()
        Image.new("RGB", (200, 400), "red").save(data, "JPEG")
        return GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.gallery.photographer, is_visible=True,
            status="completed", original_name="second.jpg", file_size=data.tell(),
            file=SimpleUploadedFile("second.jpg", data.getvalue(), content_type="image/jpeg"),
        )

    def batch(self, ids, operation=None):
        return self.client.post(self.endpoint, {"photo_ids": ids},
                                HTTP_X_PHOTO_EXPORT=str(operation or uuid4()))

    def test_batch_archive_matches_share_files_and_charges_once_each(self):
        ids = [self.photo.pk, self.second_photo().pk]
        self.config.download_limit = 2
        self.config.save(update_fields=["download_limit"])
        operation = uuid4()
        response = self.batch(ids, operation)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Downloads-Remaining"], "0")
        raw = b"".join(response.streaming_content)
        with ZipFile(BytesIO(raw)) as archive:
            self.assertEqual(archive.namelist(), ["photo-01.jpg", "photo-02.jpg"])
            spans = response["X-Photo-Spans"].split(",")
            self.assertEqual(len(spans), 2)
            for name, span, size in zip(archive.namelist(), spans, [(3000, 1500), (200, 400)]):
                offset, length = map(int, span.split(":"))
                content = raw[offset:offset + length]
                self.assertEqual(content, archive.read(name))
                with Image.open(BytesIO(content)) as image:
                    self.assertEqual(image.size, size)
                    self.assertFalse(image.getexif())
        self.assertEqual(self.batch(ids, operation).status_code, 409)
        self.assertEqual(self.export().status_code, 403)
        self.assertCountEqual(self.events.values_list("related_photo_id", flat=True), ids)

    def test_large_archive_spills_to_disk_and_releases_stream(self):
        self.config.download_limit = 2
        self.config.save(update_fields=["download_limit"])
        ids = [self.photo.pk, self.second_photo().pk]
        part = b"x" * (4 * 1024 * 1024 + 1)
        from tempfile import SpooledTemporaryFile

        streams = []

        def capture_stream(**kwargs):
            streams.append(SpooledTemporaryFile(**kwargs))
            self.addCleanup(streams[-1].close)
            return streams[-1]

        with patch("apps.galleries.photo_sharing.SpooledTemporaryFile", side_effect=capture_stream), patch(
            "apps.galleries.photo_sharing.sharing_copy", side_effect=lambda *a, **kw: BytesIO(part)
        ):
            response = self.batch(ids)
        self.assertEqual(response.status_code, 200)
        stream, = streams
        self.assertTrue(stream._rolled)
        self.assertGreater(sum(map(len, response.streaming_content)), len(part) * 2)
        self.assertTrue(stream.closed)

    def test_thirty_photo_export_and_idempotent_handoff(self):
        from .analytics import gallery_analytics_report

        self.config.download_limit = 30
        self.config.save(update_fields=["download_limit"])
        ids = [self.photo.pk] + [self.second_photo().pk for _ in range(29)]
        operation = uuid4()
        response = self.batch(ids, operation)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Downloads-Remaining"], "0")
        with ZipFile(BytesIO(b"".join(response.streaming_content))) as archive:
            self.assertEqual(len(archive.infolist()), 30)
            self.assertIsNone(archive.testzip())
        self.assertCountEqual(self.events.values_list("related_photo_id", flat=True), ids)
        shares = GalleryAnalyticsEvent.objects.filter(gallery=self.gallery, event_type="share")
        self.assertFalse(shares.exists())
        for _ in range(2):
            report = self.client.post(self.endpoint, {
                "action": "report_share", "receipt": response["X-Photo-Receipt"], "photo_ids": ids,
            }, HTTP_X_PHOTO_EXPORT=str(operation))
            self.assertEqual(report.json()["counts"], {str(pk): 1 for pk in ids})
        self.assertEqual(self.events.count(), 30)
        self.assertEqual(shares.count(), 30)
        self.assertEqual(gallery_analytics_report(gallery=self.gallery)["photo_sharing"]["total"], 30)

    def test_batch_limit_and_invalid_selection_before_render(self):
        pk = self.photo.pk
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=AssertionError):
            for ids in ([pk, pk], [pk, "invalid"], [pk + 1, pk], list(range(pk, pk + 31))):
                self.assertEqual(self.batch(ids).status_code, 400)
            # Exactly 30 passes selection validation, then fails the one-download quota.
            self.assertEqual(self.batch(list(range(pk, pk + 30))).status_code, 403)
            self.assertEqual(self.batch([pk, self.second_photo().pk]).status_code, 403)
        self.assertFalse(self.events.exists())

    def test_batch_rechecks_every_photo_before_charging(self):
        second = self.second_photo()
        self.config.download_limit = 2
        self.config.save(update_fields=["download_limit"])

        def revoke(photo, *args, **kwargs):
            data = sharing_copy(photo, *args, **kwargs)
            if photo.pk == second.pk:
                GalleryPhoto.objects.filter(pk=second.pk).update(is_visible=False)
            return data

        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=revoke):
            self.assertEqual(self.batch([self.photo.pk, second.pk]).status_code, 404)
        self.assertFalse(self.events.exists())

    def test_handoff_requires_receipt_and_counts_once_per_photo(self):
        from .analytics import gallery_analytics_report

        self.config.download_limit = 2
        self.config.save(update_fields=["download_limit"])
        ids = [self.photo.pk, self.second_photo().pk]
        operation = uuid4()
        response = self.batch(ids, operation)
        receipt = response["X-Photo-Receipt"]
        self.assertTrue(b"".join(response.streaming_content))
        shares = GalleryAnalyticsEvent.objects.filter(gallery=self.gallery, event_type="share")
        self.assertFalse(shares.exists())

        def report(selected, proof=receipt):
            return self.client.post(self.endpoint, {
                "action": "report_share", "receipt": proof, "photo_ids": selected,
            }, HTTP_X_PHOTO_EXPORT=str(operation))

        self.assertEqual(report(ids, "wrong").status_code, 403)
        self.assertEqual(report([max(ids) + 1]).status_code, 403)
        self.assertEqual(report(ids[:1]).json()["counts"], {str(ids[0]): 1})
        self.assertEqual(report(ids).json()["counts"], {str(pk): 1 for pk in ids})
        self.assertEqual(report(ids).status_code, 200)
        self.assertEqual(shares.count(), 2)
        self.assertEqual(self.events.count(), 2)
        metrics = gallery_analytics_report(gallery=self.gallery)["photo_sharing"]
        self.assertEqual(metrics["total"], 2)
        self.assertEqual(metrics["sharers"], 1)
        self.assertEqual(len(metrics["top"]), 2)

    def test_single_share_counts_require_current_permission_and_matching_export(self):
        operation = uuid4()
        response = self.export(operation=operation)
        receipt = response["X-Photo-Receipt"]
        self.assertTrue(b"".join(response.streaming_content))
        body = {"action": "report_share", "receipt": receipt, "photo_ids": [self.photo.pk]}
        self.assertEqual(self.client.post(self.endpoint, body, HTTP_X_PHOTO_EXPORT=str(uuid4())).status_code, 403)
        self.policy.download_images = False
        self.policy.save(update_fields=["download_images"])
        self.assertEqual(self.client.post(self.endpoint, body, HTTP_X_PHOTO_EXPORT=str(operation)).status_code, 403)
        self.assertFalse(GalleryAnalyticsEvent.objects.filter(gallery=self.gallery, event_type="share").exists())

    def test_duplicate_and_quota(self):
        operation = uuid4()
        self.assertEqual(self.export(operation=operation).status_code, 200)
        self.assertEqual(self.export(operation=operation).status_code, 409)
        self.assertEqual(self.export().status_code, 403)
        self.assertEqual(self.events.count(), 1)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.download_count, 1)

    def test_owner_access_separate_from_client_quota(self):
        self.assertEqual(self.export(self.owner_endpoint).status_code, 404)
        self.client.force_login(self.owner)
        operation = uuid4()
        self.assertEqual(self.export(self.owner_endpoint, operation).status_code, 200)
        self.assertEqual(self.export(self.owner_endpoint, operation).status_code, 409)
        self.assertFalse(self.events.exists())
        self.assertTrue(GalleryActivity.objects.filter(gallery=self.gallery, metadata__export_id=str(operation)).exists())

    def test_no_get_or_missing_operation_or_csrf(self):
        self.assertEqual(self.client.get(self.endpoint).status_code, 405)
        self.assertEqual(self.client.post(self.endpoint).status_code, 400)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.recipient)
        self.assertEqual(strict.post(self.endpoint, HTTP_X_PHOTO_EXPORT=str(uuid4())).status_code, 403)
        self.assertFalse(self.events.exists())

    def test_revocation_during_render(self):
        def revoke(*args, **kwargs):
            result = sharing_copy(*args, **kwargs)
            AccessToken.objects.filter(pk=self.record.pk).update(revoked_at=timezone.now())
            return result
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=revoke):
            self.assertEqual(self.export().status_code, 404)
        self.assertFalse(self.events.exists())

    def test_social_mark_change_during_render_consumes_no_quota(self):
        from apps.social_previews.models import SharingPreference

        prefs = SharingPreference.objects.create(gallery=self.gallery, social_watermark={"style": "text"})

        def change(*args, **kwargs):
            result = sharing_copy(*args, **kwargs)
            prefs.social_watermark["opacity"] = 50
            prefs.save()
            return result

        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=change):
            self.assertEqual(self.export().status_code, 403)
        self.assertFalse(self.events.exists())

    def test_watermark_change_during_render(self):
        def change(*args, **kwargs):
            result = sharing_copy(*args, **kwargs)
            GalleryPermission.objects.filter(pk=self.policy.pk).update(watermark="all")
            return result
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=change):
            self.assertEqual(self.export().status_code, 403)
        self.assertFalse(self.events.exists())

    def test_no_render_without_permissions(self):
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=AssertionError):
            GalleryPermission.objects.filter(pk=self.policy.pk).update(download_images=False)
            self.assertEqual(self.export().status_code, 403)
            self.client.force_login(self.owner)
            self.assertEqual(self.export(self.owner_endpoint).status_code, 403)
        self.assertFalse(self.events.exists())

    def test_hidden_photo_denied(self):
        self.photo.is_visible = False
        self.photo.save(update_fields=["is_visible"])
        self.assertEqual(self.export().status_code, 404)
        self.assertFalse(self.events.exists())

    def test_watermarked_export(self):
        GalleryPermission.objects.filter(pk=self.policy.pk).update(watermark="all")
        response = self.export()
        with Image.open(BytesIO(b"".join(response.streaming_content))) as photo:
            self.assertGreater(photo.getextrema()[0][1], 80)

    def test_rollback_when_activity_write_fails(self):
        with patch("apps.galleries.photo_sharing.log_gallery_activity", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.export()
        self.assertFalse(self.events.exists())
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.download_count, 0)

    def test_limit_consumed_during_render(self):
        def consume(*args, **kwargs):
            result = sharing_copy(*args, **kwargs)
            GallerySettings.objects.filter(pk=self.config.pk).update(download_limit=0)
            return result
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=consume):
            self.assertEqual(self.export().status_code, 403)
        self.assertFalse(self.events.exists())

    def test_anonymous_private_access_denied(self):
        self.client.logout()
        self.assertEqual(self.export().status_code, 403)
        self.assertEqual(self.export(self.owner_endpoint).status_code, 404)
        self.assertFalse(self.events.exists())

    def test_studio_disables_file_sharing_without_revoking_downloads(self):
        from apps.social_previews.models import SharingPreference

        SharingPreference.objects.create(gallery=self.gallery, allow_photo_sharing=False)
        self.assertEqual(self.export().status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.export(self.owner_endpoint).status_code, 403)
        self.assertFalse(self.events.exists())
        self.policy.refresh_from_db()
        self.assertTrue(self.policy.download_images)

    @override_settings(SOCIAL_PHOTO_EXPORTS_ENABLED=False)
    def test_export_rollback_blocks_both_routes_before_render(self):
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=AssertionError):
            for url, user in ((self.endpoint, self.recipient), (self.owner_endpoint, self.owner)):
                self.client.force_login(user)
                response = self.export(url)
                self.assertEqual(response.status_code, 404)
                self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(self.events.exists())

    def test_uninvited_studio_cannot_export_private_photo(self):
        outsider = User.objects.create_user(email="other-studio@example.com", password="testpass")
        PhotographerProfile.objects.create(user=outsider, slug="other-studio")
        self.client.force_login(outsider)
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=AssertionError):
            self.assertEqual(self.export().status_code, 403)
            self.assertEqual(self.export(self.owner_endpoint).status_code, 404)
        self.assertFalse(self.events.exists())

    def test_foreign_photo_cannot_be_substituted(self):
        studio = PhotographerProfile.objects.create(
            user=User.objects.create_user(email="foreign@example.com", password="testpass"),
            slug="foreign-studio",
        )
        other = Gallery.objects.create(photographer=studio, name="Other", slug="foreign-gallery",
                                       status="published", visibility="public", published_at=timezone.now())
        photo = GalleryPhoto.objects.create(
            gallery=other, photographer=studio, is_visible=True, status="completed",
            file=SimpleUploadedFile("other.jpg", b"unread"), original_name="other.jpg", file_size=6,
        )
        from django.urls import resolve
        token = resolve(self.endpoint).kwargs["token"]
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=AssertionError):
            url = reverse("galleries:client_gallery_share_photo", args=[token, photo.pk])
            self.assertEqual(self.export(url).status_code, 404)
        self.assertFalse(self.events.exists())

    def test_expired_token_and_disabled_invitation(self):
        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=AssertionError):
            AccessToken.objects.filter(pk=self.record.pk).update(expires_at=timezone.now()-timedelta(days=1))
            self.assertEqual(self.export().status_code, 404)
            AccessToken.objects.filter(pk=self.record.pk).update(expires_at=timezone.now()+timedelta(days=1))
            GalleryInvitation.objects.filter(pk=self.record.invitation_id).update(status="disabled")
            self.assertEqual(self.export().status_code, 404)
        self.assertFalse(self.events.exists())

    def test_preference_revoked_in_flight_does_not_charge(self):
        from apps.social_previews.models import SharingPreference

        def revoke(*args, **kwargs):
            result = sharing_copy(*args, **kwargs)
            SharingPreference.objects.create(gallery=self.gallery, allow_photo_sharing=False)
            return result

        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=revoke):
            self.assertEqual(self.export().status_code, 403)
        self.assertFalse(self.events.exists())
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.download_count, 0)


@override_settings(GALLERY_STORAGE_BACKEND="local", SOCIAL_PHOTO_EXPORTS_ENABLED=True)
class ExportConcurrencyTests(ExportFixture, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_two_prepared_files_compete_for_one_slot(self):
        barrier = Barrier(2)
        second = Client()
        second.force_login(self.recipient)
        # Use the same credential with separate sessions and database connections.
        def prepared(*args, **kwargs):
            data = sharing_copy(*args, **kwargs)
            barrier.wait(timeout=20)
            return data

        def submit(client):
            try:
                response = client.post(self.endpoint, HTTP_X_PHOTO_EXPORT=str(uuid4()))
                response.close()
                return response.status_code
            finally:
                connections.close_all()

        with patch("apps.galleries.photo_sharing.sharing_copy", side_effect=prepared):
            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = list(pool.map(submit, (self.client, second)))
        self.assertCountEqual(statuses, [200, 403])
        self.assertEqual(self.events.count(), 1)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.download_count, 1)

import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import PhotographerProfile
from apps.galleries.models import Gallery, GalleryPhoto, GalleryStorageDeletion


@override_settings(GALLERY_STORAGE_BACKEND="b2")
class BulkGalleryDeletionStorageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(email="bulk-delete@example.com", password="test-pass-123")
        self.user.mark_email_verified()
        self.photographer = PhotographerProfile.objects.create(user=self.user, onboarding_completed=True)
        self.gallery = Gallery.objects.create(photographer=self.photographer, name="Delete Me", slug="delete-me")
        self.photo = GalleryPhoto.objects.create(
            gallery=self.gallery,
            photographer=self.photographer,
            file=f"galleries/{self.photographer.pk}/{self.gallery.pk}/originals/photo.jpg",
            original_name="photo.jpg",
            file_size=100,
            status=GalleryPhoto.Status.COMPLETED,
        )
        self.client.force_login(self.user)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_bulk_gallery_delete_persists_cleanup_before_database_delete(self, process):
        gallery_id = self.gallery.pk
        object_key = "private/dev/" + self.photo.file.name

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("photographer_workspace:gallery_actions"),
                {"gallery_ids": [gallery_id], "action": "delete"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Gallery.objects.filter(pk=gallery_id).exists())
        deletion = GalleryStorageDeletion.objects.get(object_key=object_key)
        self.assertEqual(deletion.storage_backend, GalleryStorageDeletion.Backend.B2)
        self.assertEqual(deletion.photographer_id, self.photographer.pk)
        self.assertEqual(deletion.gallery_id, gallery_id)
        self.assertIsNone(deletion.completed_at)
        process.assert_called_once_with(retry=False)

    @patch("apps.galleries.storage_cleanup.delete_b2_object", side_effect=RuntimeError("B2 unavailable"))
    def test_failed_b2_delete_survives_gallery_database_delete_for_retry(self, delete_b2):
        gallery_id = self.gallery.pk
        object_key = "private/dev/" + self.photo.file.name

        response = self.client.post(
            reverse("photographer_workspace:gallery_actions"),
            {"gallery_ids": [gallery_id], "action": "delete"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Gallery.objects.filter(pk=gallery_id).exists())
        deletion = GalleryStorageDeletion.objects.get(object_key=object_key)
        self.assertIsNone(deletion.completed_at)
        self.assertEqual(deletion.attempts, 0)
        delete_b2.assert_not_called()
        from apps.galleries.storage_cleanup import process_storage_deletions
        process_storage_deletions()
        deletion.refresh_from_db()
        self.assertEqual(deletion.attempts, 1)
        self.assertEqual(deletion.last_error, "RuntimeError")

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_owner_can_retry_a_committed_delete(self, dispatch):
        url = reverse("photographer_workspace:gallery_actions")
        payload = {"gallery_ids": [self.gallery.pk], "action": "delete"}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        dispatch.assert_called_once_with(retry=False)

    def test_unverified_missing_selection_is_not_authorized(self):
        response = self.client.post(reverse("photographer_workspace:gallery_actions"),
                                    {"gallery_ids": ["999999"], "action": "delete"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())

    def test_foreign_deletion_receipt_does_not_authorize_retry(self):
        other = get_user_model().objects.create_user(email="other-delete@example.com", password="test-pass-123")
        other_profile = PhotographerProfile.objects.create(user=other, onboarding_completed=True)
        GalleryStorageDeletion.objects.create(
            storage_backend=GalleryStorageDeletion.Backend.B2,
            object_key=f"private/dev/galleries/{other_profile.pk}/999999/originals/photo.jpg",
            photographer_id=other_profile.pk, gallery_id=999999,
        )
        response = self.client.post(reverse("photographer_workspace:gallery_actions"),
                                    {"gallery_ids": ["999999"], "action": "delete"})
        self.assertEqual(response.status_code, 403)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_bulk_deletion_enqueues_scoped_cover_variants_not_shared_original(self, dispatch):
        from apps.galleries.cover_derivatives import cover_media_name
        from apps.galleries.derivatives import derivative_name
        from apps.galleries.storage_cleanup import process_storage_deletions

        self.gallery.cover_image = "galleries/covers/2026/12/shared.jpg"
        self.gallery.save(update_fields=["cover_image"])
        gallery_id = self.gallery.pk
        cover_name = cover_media_name(self.gallery)
        expected = {"private/dev/" + derivative_name(cover_name, kind)
                    for kind in ("thumbnail", "preview")}
        url = reverse("photographer_workspace:gallery_actions")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {"gallery_ids": [gallery_id], "action": "delete"})
        self.assertEqual(response.status_code, 302)
        keys = set(GalleryStorageDeletion.objects.filter(gallery_id=gallery_id)
                   .values_list("object_key", flat=True))
        self.assertTrue(expected.issubset(keys))
        self.assertFalse(any("shared.jpg" in key for key in keys))
        with patch("apps.galleries.storage_cleanup.delete_b2_object") as delete:
            result = process_storage_deletions()
        self.assertEqual(result["failed"], 0)
        self.assertTrue(expected.issubset({c.kwargs["key"] for c in delete.call_args_list}))

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_detail_delete_enqueues_storage_cleanup(self, dispatch):
        gallery_id = self.gallery.pk
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("photographer_workspace:gallery_workspace",
                                                kwargs={"pk": gallery_id}),
                                        {"action": "delete_gallery"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Gallery.objects.filter(pk=gallery_id).exists())
        self.assertEqual(GalleryStorageDeletion.objects.filter(gallery_id=gallery_id).count(), 4)
        dispatch.assert_called_once_with(retry=False)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_archive_permanent_delete_enqueues_storage_cleanup(self, dispatch):
        from django.utils import timezone
        self.gallery.status = Gallery.Status.ARCHIVED
        self.gallery.archived_at = timezone.now()
        self.gallery.save(update_fields=["status", "archived_at"])
        gallery_id = self.gallery.pk
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("photographer_workspace:gallery_archive_actions"),
                {"gallery_ids": [gallery_id], "action": "permanent_delete",
                 "gallery_name": self.gallery.name, "acknowledge_delete": "1"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Gallery.objects.filter(pk=gallery_id).exists())
        self.assertEqual(GalleryStorageDeletion.objects.filter(gallery_id=gallery_id).count(), 4)
        dispatch.assert_called_once_with(retry=False)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_late_photo_derivative_write_rearms_only_variant_ledger(self, dispatch):
        from django.utils import timezone
        from apps.galleries.storage_cleanup import requeue_generated_variants_for_deleted_gallery
        gallery_id = self.gallery.pk
        self.client.post(reverse("photographer_workspace:gallery_actions"),
                         {"gallery_ids": [gallery_id], "action": "delete"})
        GalleryStorageDeletion.objects.filter(gallery_id=gallery_id).update(completed_at=timezone.now(), attempts=1)
        with self.captureOnCommitCallbacks(execute=True):
            requeue_generated_variants_for_deleted_gallery(photo=self.photo)
        rows = GalleryStorageDeletion.objects.filter(gallery_id=gallery_id)
        self.assertEqual(rows.filter(object_key__contains="/variants/", completed_at__isnull=True, attempts=0).count(), 3)
        self.assertEqual(rows.filter(object_key__contains="/originals/", completed_at__isnull=False).count(), 1)
        dispatch.assert_called_once_with(retry=False)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    @patch("apps.galleries.storage_cleanup.delete_b2_object")
    def test_single_photo_delete_is_durable_and_preserves_gallery(self, delete, dispatch):
        self.gallery.image_count = 1
        self.gallery.storage_used = self.photo.file_size
        self.gallery.save(update_fields=["image_count", "storage_used"])
        photo_id = self.photo.pk
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("photographer_workspace:gallery_photo_action",
                                                kwargs={"pk": photo_id}), {"action": "delete"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GalleryPhoto.objects.filter(pk=photo_id).exists())
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (0, 0))
        self.assertEqual(GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk).count(), 4)
        delete.assert_not_called()
        dispatch.assert_called_once_with(retry=False)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    @patch("apps.galleries.storage_cleanup.delete_b2_object")
    def test_bulk_photo_delete_preserves_unselected_photo_and_counters(self, delete, dispatch):
        other = GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.photographer,
                file=f"galleries/{self.photographer.pk}/{self.gallery.pk}/originals/other.jpg",
                original_name="other.jpg", file_size=200, status=GalleryPhoto.Status.COMPLETED)
        self.gallery.image_count = 2
        self.gallery.storage_used = 300
        self.gallery.save(update_fields=["image_count", "storage_used"])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("photographer_workspace:gallery_photo_bulk_action",
                                                kwargs={"pk": self.gallery.pk}),
                        data=json.dumps({"photo_ids": [self.photo.pk], "action": "delete"}),
                        content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["deleted"], [self.photo.pk])
        self.assertFalse(GalleryPhoto.objects.filter(pk=self.photo.pk).exists())
        self.assertTrue(GalleryPhoto.objects.filter(pk=other.pk).exists())
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (1, 200))
        self.assertEqual(GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk).count(), 4)
        delete.assert_not_called()
        dispatch.assert_called_once_with(retry=False)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_late_write_after_individual_photo_delete_rearms_variants(self, dispatch):
        from django.utils import timezone
        from apps.galleries.storage_cleanup import requeue_generated_variants_for_deleted_gallery
        response = self.client.post(reverse("photographer_workspace:gallery_photo_action",
                                          kwargs={"pk": self.photo.pk}), {"action": "delete"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())
        GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk).update(completed_at=timezone.now())
        with self.captureOnCommitCallbacks(execute=True):
            requeue_generated_variants_for_deleted_gallery(photo=self.photo)
        rows = GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk)
        self.assertEqual(rows.filter(object_key__contains="/variants/", completed_at__isnull=True).count(), 3)
        self.assertEqual(rows.filter(object_key__contains="/originals/", completed_at__isnull=False).count(), 1)
        dispatch.assert_called_once_with(retry=False)

    def test_shared_detail_and_mixed_bulk_denied_before_cleanup(self):
        from apps.galleries.models import GalleryClientOwner
        owner = get_user_model().objects.create_user(email="registered-owner@example.test")
        GalleryClientOwner.objects.create(gallery=self.gallery, user=owner)
        second = Gallery.objects.create(photographer=self.photographer, name="Studio only", slug="studio-only")
        with patch("apps.dashboard.views.enqueue_gallery_storage_cleanup") as cleanup:
            detail = self.client.post(reverse("photographer_workspace:gallery_workspace", args=[self.gallery.pk]),
                                      {"action": "delete_gallery"})
            bulk = self.client.post(reverse("photographer_workspace:gallery_actions"),
                {"gallery_ids": [second.pk, self.gallery.pk], "action": "delete"})
            self.assertEqual((detail.status_code, bulk.status_code), (403, 403))
            cleanup.assert_not_called()
        self.assertEqual(Gallery.objects.filter(pk__in=[self.gallery.pk, second.pk]).count(), 2)
        self.assertTrue(GalleryPhoto.objects.filter(pk=self.photo.pk).exists())

    def test_previous_ownership_blocks_legacy_deletion_without_current_roster(self):
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=1)
        response = self.client.post(reverse("photographer_workspace:gallery_actions"),
            {"gallery_ids": [self.gallery.pk], "action": "delete"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())
        self.assertFalse(GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk).exists())

    def test_archive_order_branch_cannot_soft_delete_shared_gallery(self):
        from django.utils import timezone
        from apps.galleries.models import GalleryClientOwner, GalleryStore, GalleryOrder
        owner = get_user_model().objects.create_user(email="archived-owner@example.test")
        GalleryClientOwner.objects.create(gallery=self.gallery, user=owner)
        store, _ = GalleryStore.objects.get_or_create(gallery=self.gallery, photographer=self.photographer)
        GalleryOrder.objects.create(gallery=self.gallery, photographer=self.photographer, store=store,
            order_number="archive-hold", customer_name="Client", customer_email=owner.email)
        self.gallery.status = Gallery.Status.ARCHIVED
        self.gallery.archived_at = timezone.now()
        self.gallery.save(update_fields=["status", "archived_at"])
        response = self.client.post(reverse("photographer_workspace:gallery_archive_actions"),
            {"gallery_ids": [self.gallery.pk], "action": "permanent_delete",
             "gallery_name": self.gallery.name, "acknowledge_delete": "1"})
        self.assertEqual(response.status_code, 403)
        self.gallery.refresh_from_db()
        self.assertIsNone(self.gallery.deleted_at)
        self.assertTrue(self.gallery.orders.exists())

    def test_protected_asset_routes_block_before_queue_or_counter_changes(self):
        from apps.galleries.models import Album, GalleryClientOwner
        owner = get_user_model().objects.create_user(email="protected-client@example.test")
        GalleryClientOwner.objects.create(gallery=self.gallery, user=owner)
        album = Album.objects.create(gallery=self.gallery, name="Protected")
        with patch("apps.dashboard.views.enqueue_storage_deletions") as cleanup:
            single = self.client.post(reverse("photographer_workspace:gallery_photo_action",
                args=[self.photo.pk]), {"action": "delete"})
            bulk = self.client.post(reverse("photographer_workspace:gallery_photo_bulk_action",
                args=[self.gallery.pk]), data=json.dumps({"photo_ids": [self.photo.pk], "action": "delete"}),
                content_type="application/json")
            collection = self.client.post(reverse("photographer_workspace:album_action",
                args=[album.pk]), {"action": "delete"})
            self.assertEqual([single.status_code, bulk.status_code, collection.status_code], [403, 403, 403])
            cleanup.assert_not_called()
        self.assertTrue(self.gallery.photos.exists())
        self.assertTrue(self.gallery.albums.exists())
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_archive_restore_and_mixed_bulk_cannot_shorten_shared_retention(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.galleries.models import GalleryClientOwner
        owner = get_user_model().objects.create_user(email="archive-policy@example.test")
        GalleryClientOwner.objects.create(gallery=self.gallery, user=owner)
        future = timezone.localdate() + timedelta(days=30)
        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = future
        self.gallery.save(update_fields=["retention_type", "retention_until"])
        other = Gallery.objects.create(photographer=self.photographer, name="Studio", slug="other-retention",
                                       archived_at=timezone.now(), status=Gallery.Status.ARCHIVED)
        url = reverse("photographer_workspace:gallery_archive_actions")
        self.assertEqual(self.client.post(url, {"gallery_ids": [self.gallery.pk], "action": "archive",
            "confirm_archive": "1", "archive_reason": Gallery.ArchiveReason.OTHER,
            "retention_days": "1"}).status_code, 302)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.status, Gallery.Status.ARCHIVED)
        self.assertEqual(self.gallery.retention_until, future)
        self.assertEqual(self.client.post(url, {"gallery_ids": [other.pk, self.gallery.pk], "action": "retention",
            "retention_type": "until_date", "retention_until": timezone.localdate().isoformat()}).status_code, 403)
        other.refresh_from_db()
        self.assertIsNone(other.retention_until)
        self.assertEqual(self.client.post(url, {"gallery_ids": [self.gallery.pk], "action": "restore"}).status_code, 302)
        self.gallery.refresh_from_db()
        self.assertIsNone(self.gallery.archived_at)
        self.assertEqual(self.gallery.retention_until, future)

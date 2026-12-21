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

from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.galleries.models import GalleryStorageDeletion
from apps.galleries.storage_cleanup import enqueue_storage_deletions, process_storage_deletions


@override_settings(GALLERY_STORAGE_BACKEND="b2")
class GalleryStorageDeletionTests(TestCase):
    def item(self, key="private/dev/galleries/10/20/photo.jpg"):
        return {
            "storage_backend": "b2",
            "object_key": key,
            "photographer_id": 10,
            "gallery_id": 20,
        }

    def test_enqueue_is_idempotent(self):
        enqueue_storage_deletions([self.item(), self.item()])
        enqueue_storage_deletions([self.item()])
        self.assertEqual(GalleryStorageDeletion.objects.count(), 1)

    @patch("apps.galleries.storage_cleanup.delete_b2_object")
    def test_successful_cleanup_marks_object_complete(self, delete):
        enqueue_storage_deletions([self.item()])
        result = process_storage_deletions()
        record = GalleryStorageDeletion.objects.get()
        delete.assert_called_once_with(key="private/dev/galleries/10/20/photo.jpg")
        self.assertIsNotNone(record.completed_at)
        self.assertEqual(record.attempts, 1)
        self.assertEqual(result, {"completed": 1, "failed": 0, "exhausted": 0})

    @patch("apps.galleries.storage_cleanup.delete_b2_object", side_effect=RuntimeError("B2 unavailable"))
    def test_failed_cleanup_preserves_reference_for_retry(self, delete):
        enqueue_storage_deletions([self.item()])
        first = process_storage_deletions()
        record = GalleryStorageDeletion.objects.get()
        self.assertIsNone(record.completed_at)
        self.assertEqual(record.attempts, 1)
        self.assertEqual(record.last_error, "RuntimeError")
        self.assertEqual(first, {"completed": 0, "failed": 1, "exhausted": 0})

        delete.side_effect = None
        second = process_storage_deletions()
        record.refresh_from_db()
        self.assertIsNotNone(record.completed_at)
        self.assertEqual(record.attempts, 2)
        self.assertEqual(second, {"completed": 1, "failed": 0, "exhausted": 0})

    @patch("apps.galleries.storage_cleanup.delete_b2_object")
    def test_forged_cover_key_is_rejected(self, delete):
        GalleryStorageDeletion.objects.create(
            storage_backend="b2", object_key="private/dev/galleries/covers-v2/21/variants/thumbnail/" + "a"*64 + ".webp",
            photographer_id=10, gallery_id=20,
        )
        result = process_storage_deletions()
        self.assertEqual(result["failed"], 1)
        delete.assert_not_called()

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    @patch("apps.galleries.tasks.process_storage_deletions")
    def test_full_successful_batch_dispatches_continuation(self, process, dispatch):
        from apps.galleries.tasks import cleanup_gallery_storage_objects
        process.return_value = {"completed": 200, "failed": 0, "exhausted": 0}
        self.assertEqual(cleanup_gallery_storage_objects.run(), process.return_value)
        dispatch.assert_called_once_with(retry=False)

    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    @patch("apps.galleries.tasks.process_storage_deletions")
    def test_partial_or_failed_batch_does_not_spin(self, process, dispatch):
        from apps.galleries.tasks import cleanup_gallery_storage_objects
        for result in ({"completed": 199, "failed": 0, "exhausted": 0},
                       {"completed": 199, "failed": 1, "exhausted": 0}):
            process.return_value = result
            self.assertEqual(cleanup_gallery_storage_objects.run(), result)
        dispatch.assert_not_called()

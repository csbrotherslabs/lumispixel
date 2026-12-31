from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.test import SimpleTestCase
from PIL import Image

from .cover_audit import audit_batch
from .cover_derivatives import generate_cover_derivatives, missing_cover_variants


class CoverReliabilityTests(SimpleTestCase):
    def setUp(self):
        buf = BytesIO()
        Image.new("RGB", (2100, 1050), "navy").save(buf, "JPEG")
        self.gallery = SimpleNamespace(pk=7, cover_image=ContentFile(buf.getvalue(), name="test.jpg"))
        self.storage = InMemoryStorage()
        for module in ("cover_audit", "cover_derivatives"):
            self.enterContext(patch(f"apps.galleries.{module}.gallery_photo_storage", return_value=self.storage))

    def test_partial_repair_preserves_existing_variant(self):
        keys = missing_cover_variants(self.gallery, self.storage)
        self.assertTrue(generate_cover_derivatives(self.gallery))
        for kind, width in (("thumbnail", 960), ("preview", 1920)):
            with self.storage.open(keys[kind]) as file, Image.open(file) as image:
                image.load()
                self.assertEqual((image.format, image.width), ("WEBP", width))
        self.storage.delete(keys["preview"])
        with patch.object(self.storage, "save", wraps=self.storage.save) as save:
            generate_cover_derivatives(self.gallery)
            generate_cover_derivatives(self.gallery)
            save.assert_called_once()
            self.assertEqual(save.call_args.args[0], keys["preview"])
        self.assertEqual(missing_cover_variants(self.gallery, self.storage), {})

    def test_read_only_then_queue_missing_only(self):
        other = SimpleNamespace(pk=8, cover_image=self.gallery.cover_image)
        generate_cover_derivatives(self.gallery)
        result = audit_batch([self.gallery, other])
        self.assertEqual((result["checked"], result["missing"], result["queued"]), (2, 1, 0))
        queue = Mock()
        result = audit_batch([self.gallery, other], enqueue=queue)
        queue.assert_called_once_with(8)
        self.assertEqual(result["queued"], 1)

    def test_storage_failure_is_not_a_missing_file(self):
        queue = Mock()
        with patch.object(self.storage, "exists", side_effect=OSError), self.assertLogs("apps.galleries.cover_audit"):
            result = audit_batch([self.gallery], enqueue=queue)
        self.assertEqual(result["failed"], 1)
        queue.assert_not_called()

    def test_upload_dispatches_only_after_commit(self):
        from .signals import queue_gallery_cover_derivatives
        from .tasks import generate_gallery_cover_derivatives
        with self.settings(GALLERY_UAT_ISOLATED=False), patch("apps.galleries.derivative_dispatch.transaction.on_commit") as commit, \
                patch.object(generate_gallery_cover_derivatives, "delay") as delay:
            queue_gallery_cover_derivatives(None, self.gallery, update_fields={"name"})
            commit.assert_not_called()
            queue_gallery_cover_derivatives(None, self.gallery, update_fields={"cover_image"})
            commit.assert_called_once()
            delay.assert_not_called()
            commit.call_args.args[0]()
            delay.assert_called_once_with(7)

    def test_reconciliation_is_opt_in_and_bounded(self):
        from .tasks import reconcile_gallery_covers
        with patch("apps.galleries.cover_audit.uploaded_covers") as covers:
            with self.settings(GALLERY_COVER_RECONCILIATION_ENABLED=False):
                self.assertEqual(reconcile_gallery_covers.run(), {"disabled": True})
                covers.assert_not_called()
            with self.settings(GALLERY_COVER_RECONCILIATION_ENABLED=True), \
                    patch.object(reconcile_gallery_covers, "apply_async") as schedule, \
                    patch("apps.galleries.cover_audit.audit_batch", return_value={"checked": 50, "last_id": 81}):
                reconcile_gallery_covers.run(10, 93)
                covers.return_value.filter.assert_called_once_with(pk__gt=10, pk__lte=93)
                schedule.assert_called_once_with(args=(81, 93), expires=1800)

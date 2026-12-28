from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from apps.accounts.models import PhotographerProfile, User
from apps.galleries.models import Gallery, GalleryPermission
from apps.galleries.storage import gallery_photo_storage

from .imaging import LIMIT, SIZE, render
from .models import Preview
from .service import collect, current, namespace, preview_path, refresh
from .tasks import reconcile


def image_bytes():
    frame = Image.new("RGB", (2400, 630), "red")
    frame.paste("blue", (1200, 0, 2400, 630))
    out = BytesIO()
    exif = Image.Exif()
    exif[270] = "Private"
    frame.save(out, "JPEG", exif=exif)
    return out.getvalue()


class RenderTests(SimpleTestCase):
    def test_focal_crop(self):
        for x, channel in [(0, 0), (100, 2)]:
            data = render(BytesIO(image_bytes()), x=x, y=50, zoom=200, fit="cover", mark=None)
            self.assertLess(len(data), LIMIT)
            with Image.open(BytesIO(data)) as result:
                self.assertEqual(result.size, SIZE)
                self.assertGreater(result.getpixel((600, 300))[channel], 235)
                self.assertFalse(result.getexif())

    def test_noise_meets_budget(self):
        source = BytesIO()
        Image.effect_noise(SIZE, 150).save(source, "PNG")
        data = render(BytesIO(source.getvalue()), x=50, y=50, zoom=100, fit="contain", mark=("Photo", 5))
        self.assertLess(len(data), LIMIT)


@override_settings(SOCIAL_PREVIEWS_ENABLED=True, GALLERY_STORAGE_BACKEND="local")
class PreviewTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(override_settings(PRIVATE_MEDIA_ROOT=temp.name, MEDIA_ROOT=temp.name,
                                           STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                                                     "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}))
        user = User.objects.create_user(email="cover@example.com", password="testpass")
        owner = PhotographerProfile.objects.create(user=user, slug="test-social-cover")
        self.gallery = Gallery.objects.create(
            photographer=owner, name="Wedding", slug="test-social", status="published",
            visibility="public", published_at=timezone.now(),
            cover_image=SimpleUploadedFile("party.jpg", image_bytes(), content_type="image/jpeg"),
        )
        self.policy = GalleryPermission.objects.create(gallery=self.gallery, share_gallery=True, watermark="none")
        self.key = self.gallery.public_id
        self.storage = gallery_photo_storage()

    def test_idempotent_current_only(self):
        self.assertEqual(refresh(self.key), "generated")
        self.assertEqual(refresh(self.key), "unchanged")
        self.assertEqual(Preview.objects.count(), 1)
        url = preview_path(self.key)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.get(url.replace(str(self.key), str(uuid4()))).status_code, 404)
        self.assertNotIn("party.jpg", url)

    def test_policy_revocation_precedes_cleanup(self):
        refresh(self.key)
        row = current(self.key)
        url = preview_path(self.key)
        GalleryPermission.objects.filter(pk=self.policy.pk).update(share_gallery=False)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(refresh(self.key), "unavailable")
        self.assertFalse(self.storage.exists(row.key))
        self.assertTrue(self.gallery.cover_image.storage.exists(self.gallery.cover_image.name))

    def test_recrop_retires_previous_version(self):
        refresh(self.key)
        old = current(self.key)
        url = preview_path(self.key)
        Gallery.objects.filter(pk=self.gallery.pk).update(cover_position_x=80)
        self.assertFalse(preview_path(self.key))
        self.assertEqual(refresh(self.key), "generated")
        self.assertNotEqual(preview_path(self.key), url)
        self.assertFalse(self.storage.exists(old.key))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_private_password_and_disabled(self):
        for visibility in ("private", "password"):
            Gallery.objects.filter(pk=self.gallery.pk).update(visibility=visibility)
            self.assertEqual(refresh(self.key), "unavailable")
        Gallery.objects.filter(pk=self.gallery.pk).update(visibility="public")
        refresh(self.key)
        url = preview_path(self.key)
        with override_settings(SOCIAL_PREVIEWS_ENABLED=False):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_missing_cover_no_automatic_selection(self):
        Gallery.objects.filter(pk=self.gallery.pk).update(cover_image="")
        self.assertEqual(refresh(self.key), "unavailable")

    def test_revoke_while_rendering(self):
        def revoke(*args, **kwargs):
            GalleryPermission.objects.filter(pk=self.policy.pk).update(share_gallery=False)
            return render(*args, **kwargs)
        with patch("apps.social_previews.service.render", side_effect=revoke):
            self.assertEqual(refresh(self.key), "superseded")
        self.assertFalse(Preview.objects.exists())

    def test_lost_object_repair(self):
        refresh(self.key)
        old = current(self.key)
        self.storage.delete(old.key)
        self.assertEqual(refresh(self.key), "generated")
        self.assertNotEqual(current(self.key).pk, old.pk)

    def test_interrupted_write_reaped_after_grace(self):
        with patch("apps.social_previews.service.gallery_photo_storage", return_value=self.storage), \
                patch.object(self.storage, "save", side_effect=OSError):
            with self.assertRaises(OSError):
                refresh(self.key)
        self.assertFalse(Preview.objects.get().ready)
        collect()
        self.assertTrue(Preview.objects.exists())
        Preview.objects.update(created=timezone.now() - timedelta(hours=3))
        collect()
        self.assertFalse(Preview.objects.exists())

    def test_reconcile_includes_orphan_and_live_gallery(self):
        orphan = uuid4()
        Preview.objects.create(namespace=namespace(), gallery_uuid=orphan, revision="gone", ready=True)
        with patch("apps.social_previews.tasks.generate.delay") as delay:
            reconcile.run()
        self.assertEqual({call.args[0] for call in delay.call_args_list}, {str(orphan), str(self.key)})
        self.assertEqual(refresh(orphan), "unavailable")
        self.assertFalse(Preview.objects.filter(gallery_uuid=orphan).exists())

    def test_signal_dispatch_after_commit(self):
        with patch("apps.social_previews.tasks.generate.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self.gallery.cover_zoom = 150
                self.gallery.save(update_fields=["cover_zoom"])
                delay.assert_not_called()
            delay.assert_called_once_with(str(self.key))

    def test_selected_photo_only_and_hide_immediately(self):
        from apps.galleries.models import GalleryPhoto
        from apps.galleries.photo_test_storage import isolate_photo_storage
        isolate_photo_storage(self)
        Gallery.objects.filter(pk=self.gallery.pk).update(cover_image="")
        photo = GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.gallery.photographer,
            file=SimpleUploadedFile("cover.jpg", image_bytes(), content_type="image/jpeg"),
            original_name="cover.jpg", is_cover=False, is_visible=True, status=GalleryPhoto.Status.COMPLETED,
        )
        self.assertEqual(refresh(self.key), "unavailable")
        photo.is_cover = True
        photo.save(update_fields=["is_cover"])
        self.assertEqual(refresh(self.key), "generated")
        url = preview_path(self.key)
        self.assertEqual(self.client.get(url).status_code, 200)
        photo.is_visible = False
        photo.save(update_fields=["is_visible"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_storage_failure_keeps_cleanup_receipt(self):
        refresh(self.key)
        row = current(self.key)
        GalleryPermission.objects.filter(pk=self.policy.pk).update(share_gallery=False)
        with patch("apps.social_previews.service.gallery_photo_storage", return_value=self.storage), \
                patch.object(self.storage, "delete", side_effect=OSError):
            with self.assertRaises(OSError):
                refresh(self.key)
        self.assertTrue(Preview.objects.filter(pk=row.pk, ready=False).exists())
        Preview.objects.update(created=timezone.now() - timedelta(hours=3))
        collect()
        self.assertFalse(self.storage.exists(row.key))
        self.assertFalse(Preview.objects.exists())

    @override_settings(GALLERY_STORAGE_BACKEND="b2", B2_ENDPOINT_URL="https://example.invalid",
                       B2_BUCKET_NAME="ss1-test", B2_REGION="test", B2_ACCESS_KEY_ID="fixture",
                       B2_SECRET_ACCESS_KEY="fixture", GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_b2_private_key_and_environment_isolation(self):
        row = Preview(gallery_uuid=self.key, namespace=namespace())
        backend = gallery_photo_storage()
        self.assertEqual(backend.default_acl, "private")
        self.assertEqual(backend.location, "private/dev")
        self.assertEqual(backend._normalize_name(row.key), "private/dev/" + row.key)
        self.assertEqual(backend._get_write_parameters(row.key)["ContentType"], "image/jpeg")
        with override_settings(GALLERY_STORAGE_ENVIRONMENT="prod"):
            self.assertNotEqual(namespace(), row.namespace)

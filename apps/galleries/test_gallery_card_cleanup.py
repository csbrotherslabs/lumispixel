from io import StringIO
from unittest.mock import Mock, patch

from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings

from apps.accounts.models import User, PhotographerProfile
from apps.galleries.card_derivatives import selected_card_photo
from apps.galleries.derivatives import derivative_name
from apps.galleries.models import Gallery, GalleryPhoto
from apps.galleries.tasks import generate_gallery_photo_derivatives, generate_gallery_cover_derivatives


@override_settings(GALLERY_STORAGE_ENVIRONMENT="dev", GALLERY_STORAGE_BACKEND="b2")
class GalleryCardCleanupTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(email="card-cleanup@example.test", password="fixture-only")
        self.owner = PhotographerProfile.objects.create(user=user, onboarding_completed=True)
        self.gallery = Gallery.objects.create(photographer=self.owner, name="Card cleanup")
        self.cover = self.photo("cover", is_cover=True)
        self.other = self.photo("other")
        self.hidden = self.photo("hidden", is_visible=False)
        self.storage = Mock(location="private/dev")
        self.keys = {
            derivative_name(p.file.name, variant)
            for p in (self.cover, self.other, self.hidden) for variant in ("thumbnail", "preview", "card")
        }
        self.storage.exists.side_effect = lambda key: key in self.keys
        self.storage.delete.side_effect = lambda key: self.keys.remove(key)

    def photo(self, name, **kwargs):
        return GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.owner, original_name=name + ".jpg",
            file=f"galleries/{self.owner.pk}/{self.gallery.pk}/originals/{name}.jpg",
            status=GalleryPhoto.Status.COMPLETED, **kwargs
        )

    def run_cleanup(self, **options):
        output = StringIO()
        with patch("apps.galleries.management.commands.cleanup_unused_gallery_card_derivatives.gallery_photo_storage",
                   return_value=self.storage):
            call_command("cleanup_unused_gallery_card_derivatives", stdout=output, **options)
        return output.getvalue()

    def test_dry_run_preserves_all_and_reports_only_noncover(self):
        keys = self.keys.copy()
        result = self.run_cleanup()
        self.assertIn("would_delete=2", result)
        self.assertIn("preserved=1", result)
        self.assertEqual(keys, self.keys)
        self.storage.delete.assert_not_called()

    def test_apply_requires_quiescence_and_deletes_only_noncover(self):
        with self.assertRaises(CommandError):
            self.run_cleanup(apply=True)
        result = self.run_cleanup(apply=True, confirm_quiesced=True)
        self.assertIn("deleted=2", result)
        expected = {derivative_name(p.file.name, "card") for p in (self.other, self.hidden)}
        self.assertEqual({args.args[0] for args in self.storage.delete.call_args_list}, expected)
        self.assertIn(derivative_name(self.cover.file.name, "card"), self.keys)
        self.assertTrue(all(derivative_name(p.file.name, v) in self.keys
                            for p in (self.cover, self.other, self.hidden) for v in ("thumbnail", "preview")))
        self.assertIn("deleted=0", self.run_cleanup(apply=True, confirm_quiesced=True))

    @override_settings(GALLERY_STORAGE_ENVIRONMENT="prod")
    def test_production_is_rejected_even_for_dry_run(self):
        with self.assertRaises(CommandError):
            self.run_cleanup()
        self.storage.exists.assert_not_called()

    def test_current_cover_selection_and_upload_tasks(self):
        self.assertEqual(selected_card_photo(self.gallery).pk, self.cover.pk)
        with patch("apps.galleries.derivatives.generate_photo_derivatives", return_value=True) as generation:
            generate_gallery_photo_derivatives.run(self.other.pk)
            generation.assert_called_once_with(self.other, include_card=False)
            generation.reset_mock()
            generate_gallery_photo_derivatives.run(self.cover.pk)
            generation.assert_called_once_with(self.cover, include_card=True)
        GalleryPhoto.objects.filter(pk=self.cover.pk).update(is_visible=False)
        self.assertEqual(selected_card_photo(self.gallery).pk, self.other.pk)
        with patch("apps.galleries.derivatives.generate_card_derivative", return_value=True) as generation:
            generate_gallery_cover_derivatives.run(self.gallery.pk)
            generation.assert_called_once_with(self.other)

    def test_cover_only_backfill_dispatches_one_gallery_not_all_photos(self):
        self.keys.remove(derivative_name(self.cover.file.name, "card"))
        with patch("apps.galleries.management.commands.backfill_gallery_card_derivatives.gallery_photo_storage",
                   return_value=self.storage), patch("apps.galleries.management.commands.backfill_gallery_card_derivatives.generate_gallery_cover_derivatives.delay") as dispatch:
            call_command("backfill_gallery_card_derivatives", stdout=StringIO())
        dispatch.assert_called_once_with(self.gallery.pk)

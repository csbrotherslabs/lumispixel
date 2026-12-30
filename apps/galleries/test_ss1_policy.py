from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import SimpleTestCase, RequestFactory, override_settings
from django.utils import timezone
from PIL import Image, ImageChops

from apps.core.templatetags.social_preview import social_preview
from .photo_downloads import resized_download, sharing_copy
from .sharing_policy import allow_download, allow_link, export_mark, public_preview


class SharingPolicyTests(SimpleTestCase):
    def setUp(self):
        self.policy = SimpleNamespace(
            view_gallery=True, share_gallery=True, download_images=True, download_originals=False,
            download_expires_at=None, watermark="preview", watermark_density=3,
        )
        self.gallery = SimpleNamespace(
            visibility="public", status="published", archived_at=None, deleted_at=None,
            expires_at=None, permissions=self.policy, public_id="fixture", name="Secret title",
            photographer=SimpleNamespace(business_name="Studio", display_name="Photographer"),
        )

    @override_settings(PUBLIC_BASE_URL="", SOCIAL_PREVIEWS_ENABLED=False)
    def test_non_public_metadata_is_generic_even_for_invitation_paths(self):
        request = RequestFactory().get("/galleries/access/private-token/")
        with patch("apps.social_previews.links.reverse", return_value="/galleries/g/fixture/"), \
                patch("apps.core.templatetags.social_preview.static", return_value="/static/card.jpg"):
            for visibility in ("private", "password", "public"):
                self.gallery.visibility = visibility
                preview = social_preview({"request": request}, self.gallery)
                self.assertEqual(preview["title"], self.gallery.name if visibility == "public" else "LumisPixel Gallery")
                self.assertNotIn("private-token", str(preview))
                self.assertEqual(preview["image"], "http://testserver/static/card.jpg")
                self.assertEqual(preview["description"], "")

    def test_invalid_lifecycle_blocks_disclosure_and_exports(self):
        for field, value in (("archived_at", timezone.now()), ("deleted_at", timezone.now()),
                             ("expires_at", timezone.now()), ("status", "draft")):
            with patch.object(self.gallery, field, value):
                self.assertFalse(public_preview(self.gallery))
                self.assertFalse(allow_download(self.gallery, self.policy))

    def test_link_permission_does_not_grant_file_access(self):
        self.policy.download_images = False
        self.assertTrue(allow_link(self.gallery, self.policy))
        self.assertFalse(allow_download(self.gallery, self.policy))
        self.policy.share_gallery = False
        self.assertFalse(public_preview(self.gallery))

    def test_original_requires_all_permissions_and_no_mandatory_mark(self):
        self.assertFalse(allow_download(self.gallery, self.policy, original=True))
        self.policy.download_originals = True
        self.assertTrue(allow_download(self.gallery, self.policy, original=True))
        for field, value in (("watermark", "all"), ("view_gallery", False), ("download_images", False),
                             ("download_expires_at", timezone.now()), ("watermark", "unknown")):
            with patch.object(self.policy, field, value):
                self.assertFalse(allow_download(self.gallery, self.policy, original=True))

    def test_mark_modes(self):
        self.assertIsNone(export_mark(self.gallery, self.policy))
        self.assertEqual(export_mark(self.gallery, self.policy, preview=True), ("Studio", 3))
        self.policy.watermark = "none"
        self.assertIsNone(export_mark(self.gallery, self.policy, preview=True))
        self.policy.watermark = "all"
        self.assertEqual(export_mark(self.gallery, self.policy), ("Studio", 3))

    def test_mark_changes_pixels_and_strips_source_metadata(self):
        raw = BytesIO()
        exif = Image.Exif()
        exif[270] = "Private details"
        Image.new("RGB", (3000, 1500), "navy").save(raw, "JPEG", exif=exif)
        photo = SimpleNamespace(open_owned_file=lambda mode: BytesIO(raw.getvalue()))
        for size, edge in (("small", 1280), ("medium", 2048), ("large", 3000)):
            with Image.open(resized_download(photo, size)) as plain, \
                    Image.open(resized_download(photo, size, mark=("Studio", 3))) as marked:
                self.assertEqual(marked.size, (edge, edge // 2))
                self.assertFalse(marked.getexif())
                self.assertIsNotNone(ImageChops.difference(plain, marked).getbbox())

    def test_invalid_file_never_falls_back_to_original(self):
        with self.assertRaises(Http404):
            resized_download(SimpleNamespace(open_owned_file=lambda mode: BytesIO(b"private")), "large")

    def test_share_copy_checks_scope_visibility_and_quota_before_file_access(self):
        self.gallery.pk = self.gallery.photographer_id = 42
        photo = SimpleNamespace(gallery_id=42, photographer_id=42, is_visible=True,
                                status="ready", Status=SimpleNamespace(COMPLETED="ready"))
        for field, value in (("gallery_id", 43), ("photographer_id", 43),
                             ("is_visible", False), ("status", "pending")):
            with patch.object(photo, field, value), self.assertRaises(PermissionDenied):
                sharing_copy(photo, self.gallery, self.policy, remaining_downloads=1)
        with self.assertRaises(PermissionDenied):
            sharing_copy(photo, self.gallery, self.policy, remaining_downloads=0)

    def test_share_copy_caps_long_edge_without_upscaling_and_uses_quality_90(self):
        self.gallery.pk = self.gallery.photographer_id = 42
        photo = SimpleNamespace(gallery_id=42, photographer_id=42, is_visible=True,
                                status="ready", Status=SimpleNamespace(COMPLETED="ready"))
        reference = BytesIO()
        Image.new("RGB", (8, 8)).save(reference, "JPEG", quality=90)
        with Image.open(reference) as quality_90:
            expected_tables = quality_90.quantization
        self.policy.download_originals = True
        for size, expected in (
            ((2500, 100), (2500, 100)),
            ((4800, 1200), (3840, 960)),
            ((1200, 4800), (960, 3840)),
            ((3840, 960), (3840, 960)),
        ):
            with self.subTest(size=size):
                raw = BytesIO()
                Image.new("RGB", size, "navy").save(raw, "JPEG", quality=75)
                photo.open_owned_file = lambda mode: BytesIO(raw.getvalue())
                exported = sharing_copy(photo, self.gallery, self.policy, remaining_downloads=1)
                with Image.open(exported) as image:
                    self.assertEqual(image.size, expected)
                    self.assertEqual(image.format, "JPEG")
                    self.assertEqual(image.quantization, expected_tables)

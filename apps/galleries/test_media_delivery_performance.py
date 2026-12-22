from urllib.parse import parse_qs, urlparse

from django.test import SimpleTestCase, override_settings

from apps.galleries.media_delivery import signed_media_url
from apps.galleries.models import Gallery, GalleryPhoto


@override_settings(
    MEDIA_DELIVERY_BASE_URL="https://media.example.test",
    MEDIA_SIGNING_SECRET="thumbnail-delivery-test-secret",
    MEDIA_SIGNED_URL_TTL=900,
    GALLERY_STORAGE_ENVIRONMENT="dev",
)
class GalleryMediaDeliveryPerformanceTests(SimpleTestCase):
    def _photo(self):
        gallery = Gallery(pk=2, photographer_id=1)
        photo = GalleryPhoto(gallery=gallery, photographer_id=1, original_name="photo.jpg", file_size=100)
        photo.file.name = "galleries/1/2/originals/photo.jpg"
        return photo

    def test_gallery_delivery_url_requests_preview_variant(self):
        query = parse_qs(urlparse(self._photo().delivery_url).query)
        self.assertEqual(query["variant"], ["preview"])

    def test_thumbnail_url_requests_thumbnail_variant(self):
        query = parse_qs(urlparse(self._photo().thumbnail_url).query)
        self.assertEqual(query["variant"], ["thumbnail"])

    def test_card_thumbnail_url_requests_card_variant(self):
        query = parse_qs(urlparse(self._photo().card_thumbnail_url).query)
        self.assertEqual(query["variant"], ["card"])

    def test_original_delivery_is_explicit(self):
        query = parse_qs(urlparse(self._photo().original_delivery_url).query)
        self.assertEqual(query["variant"], ["original"])

    def test_unknown_variant_is_rejected(self):
        with self.assertRaises(ValueError):
            signed_media_url("galleries/1/2/originals/photo.jpg", variant="giant")

    def test_variant_is_bound_to_signature_without_changing_origin_path(self):
        preview = urlparse(signed_media_url("galleries/1/2/originals/photo.jpg", now=100, variant="preview"))
        original = urlparse(signed_media_url("galleries/1/2/originals/photo.jpg", now=100, variant="original"))
        self.assertEqual(preview.path, original.path)
        self.assertNotEqual(parse_qs(preview.query)["signature"], parse_qs(original.query)["signature"])

    def test_missing_or_mismatched_ownership_does_not_issue_signed_url(self):
        photo = self._photo()
        photo.photographer_id = 3
        self.assertEqual(photo.thumbnail_url, "")
        self.assertEqual(photo.card_thumbnail_url, "")
        photo = GalleryPhoto(file="galleries/1/2/originals/photo.jpg")
        self.assertEqual(photo.delivery_url, "")

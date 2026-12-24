"""Gallery catalog policy tests. No payment, upload or fulfillment calls."""
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.test import TestCase

from apps.accounts.models import PhotographerProfile

from .gallery_commerce import editor_data, resolve, save_catalog, stamp
from .models import (Gallery, GalleryPermission, GalleryStore, StoreProduct,
                     StudioPriceList, StudioPrint, StudioStorePreset)


class GalleryCommerceTests(TestCase):
    def setUp(self):
        self.owner = SimpleNamespace(membership=None)
        self.studio, self.foreign = [
            PhotographerProfile.objects.create(user=get_user_model().objects.create_user(
                email=f"catalog-{i}@example.test", password=None)) for i in (1, 2)]
        self.gallery = Gallery.objects.create(photographer=self.studio, name="Wedding", slug="wedding",
                                              status=Gallery.Status.PUBLISHED)
        self.price_list = StudioPriceList.objects.create(photographer=self.studio, name="Portraits", currency="USD")
        self.product = StudioPrint.objects.create(price_list=self.price_list, name="Print", product_type="print", price=25)
        self.preset = StudioStorePreset.objects.create(name="Wedding", price_list=self.price_list, days=30)
        self.preset.products.add(self.product)
        self.post = QueryDict(mutable=True)
        self.post.update(dict(price_list=str(self.price_list.pk), products=f"s{self.product.pk}",
                              version="new", operation="draft", allow="on"))

    def save(self):
        save_catalog(self.gallery, self.studio, self.owner, self.post)
        store = GalleryStore.objects.get(gallery=self.gallery)
        self.post["version"] = stamp(store)
        return store

    def test_draft_publish_pause_and_stale_write(self):
        store = self.save()
        self.assertFalse(store.enabled)
        self.assertIsNone(store.published_catalog)
        self.assertEqual(resolve(store, store.draft_catalog, preview=True), [self.product])
        self.post["operation"] = "publish"
        with self.assertRaises(ValidationError):
            self.save()
        GalleryPermission.objects.update_or_create(gallery=self.gallery, defaults={"purchase_prints": True})
        published = self.save()
        self.assertTrue(published.enabled)
        self.post["operation"] = "draft"
        self.post.setlist("products", [])
        draft = self.save()
        self.assertEqual(resolve(draft, draft.published_catalog), [self.product])
        self.assertFalse(resolve(draft, draft.draft_catalog, preview=True))
        self.post["operation"] = "pause"
        paused = self.save()
        self.assertFalse(paused.enabled)
        self.post["version"] = stamp(store)
        with self.assertRaises(ValidationError):
            self.save()

    def test_foreign_list_and_mixed_preset_are_rejected_or_filtered(self):
        other = StudioPriceList.objects.create(photographer=self.foreign, name="Private", currency="USD")
        foreign = StudioPrint.objects.create(price_list=other, name="Unrelated", product_type="print", price=20)
        self.preset.products.add(foreign)
        data = editor_data(GalleryStore(gallery=self.gallery, photographer=self.studio), self.owner,
                           Gallery.objects.all(), False)["catalog_data"]
        self.assertEqual(data["presets"][0]["products"], [f"s{self.product.pk}"])
        self.assertEqual(len(data["products"]), 1)
        self.post["products"] = f"s{foreign.pk}"
        with self.assertRaises(ValidationError):
            self.save()
        self.post["price_list"] = str(other.pk)
        with self.assertRaises(ValidationError):
            self.save()
        self.assertFalse(GalleryStore.objects.filter(gallery=self.gallery).exists())

    def test_scoped_member_cannot_assign_studio_inventory(self):
        self.owner = SimpleNamespace(membership=True, scope=lambda module: "assigned")
        with self.assertRaises(ValidationError):
            self.save()

    def test_legacy_prints_survive_and_digital_downloads_are_excluded(self):
        store = self.save()
        for kind in ("print", "digital_download"):
            StoreProduct.objects.create(store=store, gallery=self.gallery, photographer=self.studio,
                                        name=kind, product_type=kind, price=10)
        self.assertEqual([p.name for p in resolve(store, None)], ["print"])
        self.assertFalse(resolve(store, dict(store.draft_catalog, start="2099-01-01T00:00:00+00:00")))
        StudioPrint.objects.filter(pk=self.product.pk).update(active=False)
        self.assertFalse(resolve(store, store.draft_catalog))

    def test_photo_selection_is_gallery_scoped_and_visibility_is_rechecked(self):
        from django.test import RequestFactory
        from .models import GalleryPhoto
        from .print_photos import catalog_photos
        import json

        photo = GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.studio, original_name="one.jpg", file_size=500,
            file=f"galleries/{self.studio.pk}/{self.gallery.pk}/originals/one.jpg",
            status=GalleryPhoto.Status.COMPLETED, is_visible=True)
        other = Gallery.objects.create(photographer=self.studio, name="Other", slug="other")
        outsider = GalleryPhoto.objects.create(
            gallery=other, photographer=self.studio, original_name="two.jpg", file_size=500,
            file=f"galleries/{self.studio.pk}/{other.pk}/originals/two.jpg",
            status=GalleryPhoto.Status.COMPLETED, is_visible=True)
        self.post["photo_mode"] = "selected"
        self.post["photo_ids"] = json.dumps([str(outsider.pk)])
        with self.assertRaises(ValidationError):
            self.save()
        self.post["photo_ids"] = json.dumps([str(photo.pk)])
        plan = self.save().draft_catalog
        request = RequestFactory().get("/", {"photo": outsider.pk})
        self.assertEqual(catalog_photos(request, self.gallery, plan)["print_photo"], photo)
        GalleryPhoto.objects.filter(pk=photo.pk).update(is_visible=False)
        self.assertIsNone(catalog_photos(request, self.gallery, plan)["print_photo"])
        with self.assertRaises(ValidationError):
            self.save()

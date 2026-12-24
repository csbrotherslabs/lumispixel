"""CW1 configuration only. No provider, fulfillment or payment calls."""
import html
import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import QueryDict
from django.test import RequestFactory, SimpleTestCase, TestCase

from apps.accounts.models import PhotographerProfile
from apps.dashboard.access import StudioAccess
from apps.dashboard.models import StudioMembership

from .commerce_policy import revision
from .commerce_pricing import estimate, selling_price
from .commerce_workspace import workspace
from .gallery_commerce import resolve, save_catalog, stamp
from .models import Gallery, GalleryPermission, GalleryStore
from .studio_catalog import StudioPriceList, StudioPrint, StudioProduct, StudioStorePreset


class CommercePricingTests(SimpleTestCase):
    def test_currency_rounding_and_profit(self):
        self.assertEqual(selling_price("fixed", Decimal("5"), Decimal("40")), 45)
        self.assertEqual(selling_price("percent", Decimal("25"), Decimal("40")), 50)
        self.assertEqual(selling_price("margin", Decimal("60"), Decimal("40")), 100)
        self.assertEqual(selling_price("margin", Decimal("33"), Decimal("10")), Decimal("14.93"))
        self.assertEqual(estimate(Decimal("100"), Decimal("40")), (60, 60))
        self.assertEqual(estimate(Decimal("100"), None), (None, None))

    def test_rejects_invalid_terms(self):
        for method, value, cost in (("manual", "0", None), ("margin", "100", 1),
                                    ("fixed", "1", None), ("percent", "100", 99999999)):
            with self.subTest(method=method), self.assertRaises(ValidationError):
                selling_price(method, Decimal(value), None if cost is None else Decimal(cost))


class CommerceWorkspaceTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.studio, self.other = [
            PhotographerProfile.objects.create(user=get_user_model().objects.create_user(
                email=f"cw-{n}@example.test", password=None)) for n in range(2)]
        self.access = StudioAccess(self.studio, StudioMembership.Role.OWNER)
        self.product = StudioProduct.objects.create(photographer=self.studio, name="Canvas", state="active",
                                                   product_type="canvas", personalized=False)
        self.variant = self.product.variants.create(label="16 x 20")
        self.prices = StudioPriceList.objects.create(photographer=self.studio, name="Portraits", currency="USD")
        self.offer = StudioPrint.objects.create(price_list=self.prices, variant=self.variant,
                                                name="Canvas", product_type="canvas", price=150)
        self.gallery = Gallery.objects.create(photographer=self.studio, name="Portraits", slug="portraits",
                                              status=Gallery.Status.PUBLISHED)

    def command(self, query, data):
        request = self.factory.post("/commerce/?" + query, data)
        request.studio = self.studio
        request.user = self.studio.user
        request.studio_access = self.access
        return workspace(request, {})

    def test_member_denied_and_replayed_duplicate_does_not_mutate(self):
        data = dict(action="duplicate", selected=[str(self.product.pk)], revision="0")
        owner = self.access
        member = StudioMembership(studio=self.studio, role=StudioMembership.Role.MANAGER)
        self.access = StudioAccess(self.studio, member.role, member)
        with self.assertRaises(PermissionDenied):
            self.command("", data)
        self.access = owner
        self.assertEqual(self.command("", data).status_code, 302)
        self.assertContains(self.command("", data), "Commerce changed")
        self.assertEqual(StudioProduct.objects.count(), 2)

    def test_cross_studio_bulk_operation_is_atomic(self):
        foreign = StudioProduct.objects.create(photographer=self.other, name="Private", product_type="canvas")
        response = self.command("", dict(action="archived", revision="0", selected=[self.product.pk, foreign.pk]))
        self.assertContains(response, "Selection changed")
        self.assertNotContains(response, ">Private<")
        self.product.refresh_from_db()
        self.assertEqual(self.product.state, "active")

    def test_preview_required_and_bound_to_amount(self):
        query = "tab=pricing&edit=price"
        data = dict(revision="0", price_list=self.prices.pk, variants=[self.variant.pk],
                    method="margin", value="60", cost="40")
        preview = self.command(query, data)
        self.assertContains(preview, "Confirm prices")
        token = html.unescape(re.search('name="confirm" value="([^"]+)"', preview.content.decode())[1])
        self.assertContains(self.command(query, dict(data, confirm=token, value="55")), "Values changed")
        self.offer.refresh_from_db()
        self.assertEqual(self.offer.price, 150)
        self.assertEqual(self.command(query, dict(data, confirm=token)).status_code, 302)
        self.offer.refresh_from_db()
        self.assertEqual(self.offer.price, 100)

    def test_preset_default_and_publication_survive_new_prices(self):
        for name in ("Wedding", "Portrait"):
            response = self.command("tab=presets&edit=preset", dict(
                name=name, price_list=self.prices.pk, products=[self.offer.pk], fulfillment="studio",
                is_default="on", purchase_prints="on", revision=revision(self.studio)))
            self.assertEqual(response.status_code, 302)
        preset = StudioStorePreset.objects.get(is_default=True)
        self.assertEqual(preset.name, "Portrait")
        GalleryPermission.objects.update_or_create(gallery=self.gallery, defaults={"purchase_prints": True})
        post = QueryDict(mutable=True)
        post.update(dict(price_list=str(self.prices.pk), products=f"s{self.offer.pk}", preset=str(preset.pk),
                         version="new", operation="publish", allow="on", commerce_revision=revision(self.studio)))
        save_catalog(self.gallery, self.studio, self.access, post)
        store = GalleryStore.objects.get(gallery=self.gallery)
        self.offer.price = 180
        self.offer.save()
        self.assertEqual(resolve(store, store.published_catalog)[0].price, 150)
        self.product.state = "archived"
        self.product.save()
        self.assertFalse(resolve(store, store.published_catalog))
        post["version"] = stamp(store)
        with self.assertRaises(ValidationError):
            save_catalog(self.gallery, self.studio, self.access, post)

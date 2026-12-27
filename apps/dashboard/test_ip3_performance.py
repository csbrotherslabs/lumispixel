"""Database-backed contracts for demand-driven workspace reads."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.clients.models import Client, ClientInvoice, ClientSession, InvoicePayment
from apps.dashboard.access import StudioAccess
from apps.dashboard.dashboard_data import build_dashboard
from apps.dashboard.models import StudioMembership
from apps.dashboard.test_dashboard import make_user
from apps.galleries.models import (
    Album, AlbumPhoto, Gallery, GalleryActivity, GalleryAnalyticsEvent,
    GalleryInvitation, GalleryOrder, GalleryPermission, GalleryPhoto,
    GalleryPhotoComment, GallerySettings, GalleryStore,
)


class GalleryTabReadsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("ip3-owner@example.com")
        cls.studio = PhotographerProfile.objects.create(
            user=cls.owner, slug="ip3-owner", onboarding_completed=True,
            default_currency="USD",
        )
        cls.gallery = Gallery.objects.create(
            photographer=cls.studio, name="IP3 gallery", slug="ip3-gallery",
        )
        cls.url = reverse("photographer_workspace:gallery_workspace", args=[cls.gallery.pk])
        cls.photo = GalleryPhoto.objects.create(
            gallery=cls.gallery, photographer=cls.studio,
            file=f"galleries/{cls.studio.pk}/{cls.gallery.pk}/originals/test.jpg",
            original_name="test.jpg", status=GalleryPhoto.Status.COMPLETED,
        )
        cls.album = Album.objects.create(gallery=cls.gallery, name="IP3 album", visibility=Album.Visibility.PUBLIC, cover_photo=cls.photo)
        AlbumPhoto.objects.create(album=cls.album, photo=cls.photo)
        GalleryInvitation.objects.create(gallery=cls.gallery, client_name="Saved client", email="saved@example.com", status=GalleryInvitation.Status.NOT_SENT)
        GalleryInvitation.objects.create(gallery=cls.gallery, client_name="Active client", email="active@example.com", status=GalleryInvitation.Status.ACTIVE)
        cls.store = GalleryStore.objects.create(gallery=cls.gallery, photographer=cls.studio, name="IP3 store")
        for i, (status, total) in enumerate((
            (GalleryOrder.Status.PAID, "20.00"),
            (GalleryOrder.Status.COMPLETED, "40.00"),
            (GalleryOrder.Status.PENDING, "90.00"),
        )):
            GalleryOrder.objects.create(
                gallery=cls.gallery, photographer=cls.studio, store=cls.store,
                order_number=f"IP3-{i}", customer_name="Client",
                customer_email="buyer@example.com", payment_status=status, total=Decimal(total),
            )
        for event_type in (GalleryAnalyticsEvent.EventType.FAVORITE, GalleryAnalyticsEvent.EventType.FAVORITE, GalleryAnalyticsEvent.EventType.DOWNLOAD):
            GalleryAnalyticsEvent.objects.create(gallery=cls.gallery, photographer=cls.studio, related_photo=cls.photo, event_type=event_type)
        for body in ("First", "Second"):
            GalleryPhotoComment.objects.create(gallery=cls.gallery, photo=cls.photo, author=cls.owner, body=body)
        GalleryActivity.objects.create(
            gallery=cls.gallery, photographer=cls.studio, title="IP3 download",
            actor_type=GalleryActivity.ActorType.CLIENT, event_type=GalleryActivity.EventType.PHOTO_DOWNLOADED,
        )

    def setUp(self):
        self.client.force_login(self.owner)

    def test_inactive_tabs_do_not_query_unrelated_tables(self):
        tables = [model._meta.db_table.lower() for model in (
            GalleryPhoto, Album, GalleryInvitation, GalleryOrder,
            GalleryStore, GalleryActivity, GalleryPermission, GallerySettings,
        )]
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        sql = "\n".join(item["sql"].lower() for item in captured.captured_queries)
        # The overview may look up a selected cover photo. The tab-specific
        # stores, invitations, activity and settings are never needed here.
        for table in tables[1:]:
            with self.subTest(table=table):
                self.assertNotIn('"' + table + '"', sql)

    def test_overview_details_are_private_and_bounded(self):
        for index in range(4):
            GalleryActivity.objects.create(
                gallery=self.gallery, photographer=self.studio, title=f"Private title {index}",
                actor_type=GalleryActivity.ActorType.CLIENT,
                event_type=GalleryActivity.EventType.PHOTO_DOWNLOADED,
            )
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(self.url, {"tab": "overview", "detail": "delivery-activity"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        data = response.json()
        self.assertEqual(set(data), {"downloads", "activity"})
        self.assertEqual(len(data["activity"]), 3)
        for row in data["activity"]:
            self.assertEqual(set(row), {"label", "date"})
            self.assertNotIn("Private title", row["label"])
        for model in (GallerySettings, GalleryActivity):
            table = connection.ops.quote_name(model._meta.db_table)
            self.assertEqual(sum(table in q["sql"] for q in captured), 1)

    def test_photo_counts_and_loaded_owner(self):
        response = self.client.get(self.url, {"tab": "photos"})
        self.assertEqual(response.status_code, 200)
        photo = response.context["photos"][0]
        self.assertEqual((photo.client_favorite_count, photo.client_download_count, photo.client_comment_count), (2, 1, 2))
        with self.assertNumQueries(0):
            self.assertEqual(photo.gallery.pk, self.gallery.pk)
        self.assertNotIn("store_summary", response.context)

    def test_album_counts_and_cover_are_reused(self):
        response = self.client.get(self.url, {"tab": "albums"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["value"] for item in response.context["album_summary"]], [1, 1, 0, 0])
        album = response.context["albums"][0]
        self.assertEqual(album.photo_count, 1)
        with self.assertNumQueries(0):
            self.assertEqual(album.cover_photo.gallery.pk, self.gallery.pk)

    def test_al1_filters_keep_gallery_totals_and_preserve_query_in_pagination(self):
        Album.objects.bulk_create([
            Album(gallery=self.gallery, name=f"Reception {i:02d}",
                  visibility=Album.Visibility.CLIENT_ONLY)
            for i in range(26)
        ])
        Album.objects.create(gallery=self.gallery, name="Hidden collection",
                             visibility=Album.Visibility.HIDDEN)
        params = {"tab": "albums", "q": "Reception", "visibility": "client_only", "sort": "name"}
        first = self.client.get(self.url, params)
        self.assertEqual(first.status_code, 200)
        self.assertEqual([item["value"] for item in first.context["album_summary"]], [28, 1, 26, 1])
        self.assertEqual(first.context["album_page"].paginator.count, 26)
        self.assertEqual(len(first.context["albums"]), 24)
        self.assertEqual(first.context["albums"][0].name, "Reception 00")
        self.assertContains(first, "q=Reception")
        self.assertContains(first, "visibility=client_only")
        second = self.client.get(self.url, {**params, "page": 2})
        self.assertEqual(second.status_code, 200)
        self.assertEqual([a.name for a in second.context["albums"]], ["Reception 24", "Reception 25"])
        empty = self.client.get(self.url, {"tab": "albums", "q": "nonexistent"})
        self.assertContains(empty, "No albums found")
        self.assertNotContains(empty, "Create your first album")

    def test_al1_cover_fallback_is_read_only_and_scoped(self):
        fallback_album = Album.objects.create(gallery=self.gallery, name="Fallback")
        AlbumPhoto.objects.create(album=fallback_album, photo=self.photo, position=2)
        pending = GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.studio,
            original_name="pending.jpg", status=GalleryPhoto.Status.QUEUED)
        AlbumPhoto.objects.create(album=fallback_album, photo=pending, position=1)
        response = self.client.get(self.url, {"tab": "albums", "q": "Fallback"})
        self.assertEqual(response.status_code, 200)
        card = response.context["albums"][0]
        self.assertEqual(card.fallback_photo_id, self.photo.pk)
        self.assertIn("variant=thumbnail", card.card_cover_url)
        fallback_album.refresh_from_db()
        self.assertIsNone(fallback_album.cover_photo_id)
        self.assertEqual(card.photo_count, 2)

    def test_al1_listing_query_count_does_not_grow_per_cover(self):
        with CaptureQueriesContext(connection) as small:
            self.client.get(self.url, {"tab": "albums"})
        albums = Album.objects.bulk_create([
            Album(gallery=self.gallery, name=f"Collection {i:02d}")
            for i in range(30)
        ])
        AlbumPhoto.objects.bulk_create([AlbumPhoto(album=album, photo=self.photo) for album in albums])
        with CaptureQueriesContext(connection) as large:
            response = self.client.get(self.url, {"tab": "albums"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["albums"]), 24)
        self.assertLessEqual(len(large), len(small) + 1)

    def test_gallery_list_selects_one_eligible_cover_id(self):
        GalleryPhoto.objects.filter(pk=self.photo.pk).update(is_cover=True)
        GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.studio,
            original_name="newer.jpg", status=GalleryPhoto.Status.COMPLETED,
        )
        GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.studio,
            original_name="hidden.jpg", status=GalleryPhoto.Status.COMPLETED,
            is_cover=True, is_visible=False,
        )
        response = self.client.get(reverse("photographer_workspace:all_galleries"))
        self.assertEqual(response.status_code, 200)
        gallery = response.context["gallery_page"].object_list[0]
        self.assertEqual(gallery.card_photo_id, self.photo.pk)
        self.assertFalse(hasattr(gallery, "card_photos"))
        counts = {item["label"]: item["value"] for item in response.context["gallery_summary_strip"]}
        self.assertEqual(counts["All Galleries"], 1)

    def test_gallery_dashboard_counts_match_pipeline(self):
        Gallery.objects.create(photographer=self.studio, name="Ready", slug="ready", status=Gallery.Status.READY)
        Gallery.objects.create(photographer=self.studio, name="Delivered", slug="delivered", status=Gallery.Status.DELIVERED)
        response = self.client.get(reverse("photographer_workspace:galleries"))
        self.assertEqual(response.status_code, 200)
        counts = {item["label"]: item["value"] for item in response.context["gallery_summary"]}
        self.assertEqual(counts["Total Galleries"], 3)
        self.assertEqual(counts["Active Galleries"], 2)
        self.assertEqual(counts["Ready to Deliver"], 1)

    def test_client_summary_counts(self):
        Client.objects.create(photographer=self.studio, first_name="Active", last_name="Client", status=Client.Status.ACTIVE)
        response = self.client.get(reverse("photographer_workspace:clients"))
        self.assertEqual(response.status_code, 200)
        counts = {item["label"]: item["value"] for item in response.context["client_summary"]}
        self.assertEqual(counts["Total Clients"], 1)
        self.assertEqual(counts["Active Clients"], 1)
        self.assertEqual(counts["New This Month"], 1)

    def test_store_totals_preserve_paid_only_revenue(self):
        response = self.client.get(self.url, {"tab": "store"})
        self.assertEqual(response.status_code, 200)
        summary = response.context["store_summary"]
        self.assertEqual(summary["orders"], 3)
        self.assertEqual(summary["revenue"], Decimal("60.00"))
        self.assertEqual(summary["average"], Decimal("30.00"))

    def test_access_activity_and_settings_tabs(self):
        access = self.client.get(self.url, {"tab": "client-access"})
        self.assertEqual(access.status_code, 200)
        self.assertEqual(access.context["unsent_invitation_count"], 1)
        self.assertEqual(access.context["access_summary"]["sessions"], 1)
        activity = self.client.get(self.url, {"tab": "activity"})
        self.assertEqual(activity.status_code, 200)
        self.assertEqual(activity.context["activity_summary"]["downloads"], 1)
        self.assertContains(activity, "IP3 download")
        export = self.client.get(self.url, {"tab": "activity", "export": "csv"})
        self.assertEqual(export.status_code, 200)
        self.assertIn(b"IP3 download", export.content)
        settings = self.client.get(self.url, {"tab": "settings"})
        self.assertEqual(settings.status_code, 200)
        self.assertIsNotNone(settings.context["general_form"])
        self.assertFalse(GallerySettings.objects.filter(gallery=self.gallery).exists())
        self.assertFalse(GalleryPermission.objects.filter(gallery=self.gallery).exists())

    def test_store_denied_to_assigned_photographer_and_foreign_gallery_denied(self):
        worker = make_user("ip3-worker@example.com")
        member = StudioMembership.objects.create(
            studio=self.studio, user=worker, role=StudioMembership.Role.PHOTOGRAPHER,
            status=StudioMembership.Status.ACTIVE,
        )
        self.gallery.assigned_members.add(member)
        self.client.force_login(worker)
        self.assertEqual(self.client.get(self.url, {"tab": "photos"}).status_code, 200)
        self.assertEqual(self.client.get(self.url, {"tab": "store"}).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"action": "toggle_store"}).status_code, 403)
        foreign_user = make_user("ip3-foreign@example.com")
        foreign_studio = PhotographerProfile.objects.create(user=foreign_user, slug="ip3-foreign", onboarding_completed=True)
        foreign = Gallery.objects.create(photographer=foreign_studio, name="Foreign", slug="foreign")
        url = reverse("photographer_workspace:gallery_workspace", args=[foreign.pk])
        self.assertEqual(self.client.get(url, {"tab": "photos"}).status_code, 404)


class DashboardAggregateTests(TestCase):
    def test_conditional_totals_preserve_financial_and_booking_semantics(self):
        owner = make_user("ip3-dashboard@example.com")
        studio = PhotographerProfile.objects.create(user=owner, slug="ip3-dashboard", onboarding_completed=True, default_currency="USD")
        client = Client.objects.create(photographer=studio, first_name="IP3", last_name="Client")
        now = timezone.now()
        today = timezone.localtime(now).date()
        invoice = ClientInvoice.objects.create(
            photographer=studio, client=client, invoice_number="IP3-INV",
            total=Decimal("500"), amount_paid=Decimal("100"), due_date=today-timedelta(days=1),
            status=ClientInvoice.Status.PARTIALLY_PAID,
        )
        InvoicePayment.objects.create(photographer=studio, invoice=invoice, amount=Decimal("100"), paid_at=now)
        InvoicePayment.objects.create(photographer=studio, invoice=invoice, amount=Decimal("50"), status=InvoicePayment.Status.PENDING, paid_at=now)
        previous = timezone.localtime(now).replace(day=1) - timedelta(days=1)
        InvoicePayment.objects.create(photographer=studio, invoice=invoice, amount=Decimal("50"), paid_at=previous)
        ClientSession.objects.create(photographer=studio, client=client, session_type="Portrait", starts_at=now+timedelta(days=1), status=ClientSession.Status.CONFIRMED)
        ClientSession.objects.create(photographer=studio, client=client, session_type="Cancelled", starts_at=now+timedelta(days=2), status=ClientSession.Status.CANCELLED)
        Gallery.objects.create(photographer=studio, name="Queue", slug="queue", status=Gallery.Status.REVIEW, storage_used=123)
        access = StudioAccess(studio, StudioMembership.Role.OWNER)
        with patch("apps.dashboard.dashboard_data.build_ai_wallet", return_value={}):
            result = build_dashboard(access, now=now)
        kpis = {item["label"]: item for item in result["kpis"]}
        self.assertEqual(kpis["Revenue this month"]["value"], "USD 100.00")
        self.assertEqual(kpis["Revenue this month"]["change"], "100%")
        self.assertEqual(kpis["Outstanding payments"]["value"], "USD 400.00")
        self.assertEqual(kpis["Upcoming bookings"]["value"], 1)
        self.assertEqual(kpis["Galleries awaiting delivery"]["value"], 1)
        self.assertEqual(result["storage_bytes"], 123)
        self.assertTrue(any("1 overdue invoice" in item["title"] for item in result["attention_items"]))

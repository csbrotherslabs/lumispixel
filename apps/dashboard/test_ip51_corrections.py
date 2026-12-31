"""Targeted IP5.1 contracts: preserve access and display semantics."""
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from apps.billing.ai_usage import get_usage_balance
from apps.billing.models import AIUsageAccount
from apps.billing.services import ensure_subscription, get_allowance, get_subscription_allowance
from apps.clients.models import Client
from apps.dashboard.access import StudioAccess
from apps.dashboard.models import StudioMembership
from apps.dashboard.onboarding import build_onboarding
from apps.dashboard.test_dashboard import make_user
from apps.galleries.models import (
    AccessToken, Gallery, GalleryActivity, GalleryAnalyticsEvent,
    GalleryInvitation, GalleryPermission, GalleryPhoto, GallerySettings,
)
from apps.galleries.tests import TEST_MEDIA_DELIVERY_SETTINGS
from apps.galleries.views import _client_gallery_access


@override_settings(**TEST_MEDIA_DELIVERY_SETTINGS)
class TargetedCorrectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("ip51-owner@example.com")
        cls.studio = PhotographerProfile.objects.create(
            user=cls.owner, slug="ip51-owner", onboarding_completed=True,
        )
        cls.guest = make_user("ip51-guest@example.com", User.PrimaryRole.CLIENT)
        ClientProfile.objects.update_or_create(user=cls.guest, defaults={"onboarding_completed": True})
        cls.gallery = Gallery.objects.create(
            photographer=cls.studio, name="IP51 gallery", slug="ip51-gallery",
            status=Gallery.Status.PUBLISHED, visibility=Gallery.Visibility.PUBLIC,
        )
        cls.photo = GalleryPhoto.objects.create(
            photographer=cls.studio, gallery=cls.gallery, original_name="synthetic.jpg",
            file=f"galleries/{cls.studio.pk}/{cls.gallery.pk}/originals/synthetic.jpg",
            status=GalleryPhoto.Status.COMPLETED,
        )
        cls.invite = GalleryInvitation.objects.create(gallery=cls.gallery,
            client_name="Synthetic", email=cls.guest.email, status=GalleryInvitation.Status.ACTIVE)
        cls.token, cls.raw = AccessToken.issue(cls.invite)
        cls.url = reverse("galleries:client_gallery_access", args=[cls.raw])

    def test_joined_policy_defaults_and_explicit_denial(self):
        request = RequestFactory().get(self.url)
        request.user = self.guest
        with self.assertNumQueries(1):
            _, _, gallery, permissions, settings = _client_gallery_access(self.raw, request)
            self.assertTrue(permissions.view_gallery)
            self.assertEqual(settings.gallery_url, gallery.slug)
        self.assertFalse(GalleryPermission.objects.filter(gallery=self.gallery).exists())
        self.assertFalse(GallerySettings.objects.filter(gallery=self.gallery).exists())
        GalleryPermission.objects.create(gallery=self.gallery, view_gallery=False)
        self.client.force_login(self.guest)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(reverse("galleries:stable_gallery_access", args=[self.gallery.public_id])).status_code, 404)

    def test_invited_counts_and_limit_keep_token_semantics(self):
        for visitor, kind in ((self.token.token_hash, "favorite"), ("other", "favorite"),
                              (self.token.token_hash, "download"), ("other", "download")):
            GalleryAnalyticsEvent.objects.create(
                gallery=self.gallery, photographer=self.studio, related_photo=self.photo,
                visitor_identifier=visitor, event_type=kind,
            )
        # A signed-in viewer must not inherit another visitor's token-only favorite.
        self.assertTrue(self.client.get(self.url).context["photos"][0].is_client_favorite)
        self.client.force_login(self.guest)
        self.assertFalse(self.client.get(self.url).context["photos"][0].is_client_favorite)
        GalleryAnalyticsEvent.objects.filter(
            gallery=self.gallery, visitor_identifier=self.token.token_hash, event_type="favorite",
        ).update(authenticated_user=self.guest)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        photo = response.context["photos"][0]
        self.assertTrue(photo.is_client_favorite)
        self.assertEqual(photo.client_favorite_count, 2)
        self.assertEqual(photo.client_download_count, 2)
        self.assertIsNone(response.context["remaining_downloads"])
        GallerySettings.objects.create(gallery=self.gallery, gallery_url=self.gallery.slug, download_limit=1)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["remaining_downloads"], 0)
        self.assertFalse(response.context["can_download"])
        self.assertFalse(response.context["can_download_gallery"])

    def test_client_shell_retains_account_scripts_but_skips_marketing_plugins(self):
        self.client.force_login(self.guest)
        response = self.client.get(reverse("clients:dashboard"))
        self.assertEqual(response.status_code, 200)
        for script in ("theme.js", "client_dashboard.js", "notification_drawer.js", "workspace_switcher.js"):
            self.assertContains(response, script)
        for script in ("swiper-gl.min.js", "isotope-init.js", "cursor-effect.js", "homepage_pricing.js"):
            self.assertNotContains(response, script)

    def test_onboarding_flags_use_one_query_and_preserve_values(self):
        access = StudioAccess(self.studio, StudioMembership.Role.OWNER)
        with self.assertNumQueries(1):
            progress = build_onboarding(access)
        self.assertEqual([s["complete"] for s in progress["steps"]], [False, False, True, False])
        Client.objects.create(photographer=self.studio, first_name="Synthetic", last_name="Client")
        GalleryActivity.objects.create(gallery=self.gallery, photographer=self.studio,
            title="Shared", event_type=GalleryActivity.EventType.GALLERY_SHARED,
            actor_type=GalleryActivity.ActorType.PHOTOGRAPHER)
        with self.assertNumQueries(1):
            progress = build_onboarding(access)
        self.assertEqual([s["complete"] for s in progress["steps"]], [True, False, True, True])

    def test_subscription_display_allowance_and_warm_usage_account(self):
        subscription = ensure_subscription(self.studio)
        expected = get_allowance(self.studio, "storage_bytes")
        with self.assertNumQueries(1):
            actual = get_subscription_allowance(subscription, "storage_bytes")
        self.assertEqual(actual, expected)
        before = get_usage_balance(self.studio)
        with CaptureQueriesContext(connection) as captured:
            after = get_usage_balance(self.studio)
        self.assertEqual(before, after)
        table = AIUsageAccount._meta.db_table.lower()
        # Account is joined by ID in the period filter; only one actual account
        # SELECT should be issued for the already-provisioned balance.
        reads = [item["sql"] for item in captured.captured_queries
                 if ('from "' + table + '"') in item["sql"].lower()]
        self.assertEqual(len(reads), 1)

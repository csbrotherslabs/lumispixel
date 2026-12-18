"""IW14 C: mature retention, explainable health and marketplace provenance."""
from datetime import datetime, time, timedelta, timezone as utc_timezone
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.accounts.services import create_photographer_workspace
from apps.clients.models import Client, ClientSession, Lead
from apps.galleries.models import Gallery, GalleryPhoto
from apps.marketplace.models import PlatformBooking
from .intelligence_contracts import Period
from .iw14_events import capture_creation, process_pending
from .iw14_health import onboarding_review
from .iw14_marketplace import marketplace_observations
from .iw14_metrics import growth_readings
from .iw14_models import ProductEventKind as K, ProductWorkspaceDay
from .iw14_retention import reconcile_retention, reconcile_inactivity

User = get_user_model()


@override_settings(IW14_EVENT_CAPTURE_ENABLED=True, IW14_EVENT_PROCESSING_ENABLED=True)
class RetentionTests(TestCase):
    def day(self, elapsed):
        return datetime.combine(timezone.now().astimezone(utc_timezone.utc).date()-timedelta(days=elapsed),
                                time.min, tzinfo=utc_timezone.utc)

    def owner(self, label, when):
        with patch("django.utils.timezone.now", return_value=when):
            user = User.objects.create_user(email=label+"@example.test")
            workspace, _ = create_photographer_workspace(user)
        return workspace

    def activate(self, workspace, when):
        with patch("django.utils.timezone.now", return_value=when):
            gallery = Gallery.objects.create(photographer=workspace, name="Synthetic", slug="synthetic")
            capture_creation(K.GALLERY_CREATED, source_id=gallery.pk, workspace_id=workspace.pk)
            photo = GalleryPhoto.objects.create(gallery=gallery, photographer=workspace,
                file="synthetic.jpg", file_size=10, original_name="synthetic.jpg", status=GalleryPhoto.Status.COMPLETED)
            capture_creation(K.UPLOAD_FINALIZED, source_id=photo.pk, workspace_id=workspace.pk)

    def lead(self, workspace, when, capture=True):
        with patch("django.utils.timezone.now", return_value=when):
            lead = Lead.objects.create(photographer=workspace, first_name="Synthetic")
            if capture:
                capture_creation(K.LEAD_CREATED, source_id=lead.pk, workspace_id=workspace.pk)
        return lead

    def readings(self, period):
        return {r.key:r for r in growth_readings(period)}

    def test_retention_maturity_boundaries_and_distinct_denominator(self):
        start = self.day(65)
        period = Period(start, start+timedelta(days=1))
        first = self.owner("retained", start)
        second = self.owner("not-retained", start)
        self.owner("never-activated", start)
        self.activate(first, start+timedelta(days=1))
        self.activate(second, start+timedelta(days=1))
        self.lead(first, start+timedelta(days=30))
        self.lead(first, start+timedelta(days=59))
        self.lead(second, start+timedelta(days=29))
        self.lead(second, start+timedelta(days=60))
        process_pending()
        self.assertIsNone(reconcile_retention(period))
        with override_settings(IW14_SYNTHETIC_COVERAGE_START=start.date()):
            self.assertEqual(reconcile_retention(period), (2, 1))
            values = self.readings(period)
            self.assertEqual(values["growth.activity_retention_rate"].value, Decimal("50"))
            self.assertEqual(values["growth.retention_cohort_size"].value, 2)
            self.assertIsNone(reconcile_retention(Period(self.day(59), self.day(58))))
            self.lead(second, start+timedelta(days=31), capture=False)
            self.assertIsNone(reconcile_retention(period))

    def test_inactivity_requires_prior_activity_and_complete_source_coverage(self):
        close = self.day(0)
        start = close-timedelta(days=60)
        inactive = self.owner("inactive", start)
        active = self.owner("recent", start)
        self.owner("never-active", start)
        self.lead(inactive, start+timedelta(days=10))
        self.lead(active, start+timedelta(days=10))
        self.lead(active, close-timedelta(days=1))
        process_pending()
        with override_settings(IW14_SYNTHETIC_COVERAGE_START=start.date()):
            self.assertEqual(reconcile_inactivity(close), {inactive.pk})
            period = Period(close-timedelta(days=1), close)
            self.assertEqual(self.readings(period)["growth.observed_inactive_workspaces_30d"].value, 1)
            ProductWorkspaceDay.objects.filter(workspace=inactive).update(event_count=99)
            self.assertIsNone(self.readings(period)["growth.observed_inactive_workspaces_30d"].value)
            self.lead(inactive, close-timedelta(days=2), capture=False)
            self.assertIsNone(reconcile_inactivity(close))

    def test_empty_mature_retention_not_zero_percent(self):
        start = self.day(65)
        period = Period(start, start+timedelta(days=1))
        process_pending()
        with override_settings(IW14_SYNTHETIC_COVERAGE_START=start.date()):
            values = self.readings(period)
            self.assertEqual(values["growth.retention_cohort_size"].value, 0)
            self.assertEqual(values["growth.retained_workspaces"].value, 0)
            self.assertIsNone(values["growth.activity_retention_rate"].value)

    def test_health_uses_iw6_and_existing_authority(self):
        workspace = self.owner("health", self.day(10))
        User.objects.filter(pk=workspace.user_id).update(date_joined=self.day(10), onboarding_completed=False)
        admin = User.objects.create_superuser(email="health-admin@example.test")
        self.assertEqual(onboarding_review(admin, workspace.pk)[0]["code"], "owner_account_onboarding_7d")
        with self.assertRaises(PermissionDenied):
            onboarding_review(workspace.user, workspace.pk)
        with self.assertRaises(PermissionDenied):
            onboarding_review(admin, workspace.pk+10000)
        User.objects.filter(pk=workspace.user_id).update(onboarding_completed=True)
        self.assertEqual(onboarding_review(admin, workspace.pk), ())
        with override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False):
            self.assertEqual(onboarding_review(admin, workspace.pk), ())

    def test_marketplace_provenance_distinct_and_ack_separate(self):
        start = self.day(3)
        period = Period(start, start+timedelta(days=2))
        workspace = self.owner("marketplace", start)
        other = self.owner("other-marketplace", start)
        client = Client.objects.create(photographer=workspace, first_name="Synthetic")
        with patch("django.utils.timezone.now", return_value=start+timedelta(hours=1)):
            for i in range(3):
                session = ClientSession.objects.create(photographer=workspace, client=client,
                    session_type="Synthetic", starts_at=start+timedelta(days=5))
                if i != 2:
                    PlatformBooking.objects.create(session=session, photographer=workspace,
                        acknowledged_at=start+timedelta(days=1) if i == 0 else None)
        process_pending()
        values = self.readings(period)
        self.assertEqual(values["growth.observed_marketplace_bookings"].value, 2)
        self.assertEqual(values["growth.observed_marketplace_booking_workspaces"].value, 1)
        self.assertEqual(values["growth.observed_marketplace_acknowledgements"].value, 1)
        self.assertIsNone(values["growth.marketplace_search_conversion_rate"].value)
        self.assertIsNone(values["growth.marketplace_liquidity_rate"].value)
        PlatformBooking.objects.filter(photographer=workspace).update(photographer=other)
        self.assertIsNone(marketplace_observations(period))
        self.assertIsNone(self.readings(period)["growth.observed_marketplace_bookings"].value)

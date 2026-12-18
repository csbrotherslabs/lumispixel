"""Acquisition, finalized-upload evidence, cohort maturity and usage counting."""
from datetime import datetime, time, timedelta, timezone as utc_timezone
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.accounts.services import SignupPayload, create_photographer_account, create_photographer_workspace
from apps.accounts.models import PhotographerProfile
from apps.galleries.models import Gallery, GalleryPhoto
from .intelligence_contracts import Period
from .iw14_events import capture_creation, process_pending
from .iw14_models import ProductEvent, ProductEventKind as K
from .iw14_metrics import growth_readings
from .iw14_cohorts import reconcile_activation

User=get_user_model()


@override_settings(IW14_EVENT_CAPTURE_ENABLED=True,IW14_EVENT_PROCESSING_ENABLED=True)
class JourneyTests(TestCase):
    def day(self, offset):
        return datetime.combine(timezone.now().astimezone(utc_timezone.utc).date()-timedelta(days=offset),
                                time.min,tzinfo=utc_timezone.utc)

    def entry(self, email, when):
        with patch("django.utils.timezone.now", return_value=when):
            owner=User.objects.create_user(email=email)
            profile,created=create_photographer_workspace(owner)
            self.assertTrue(created)
            return profile

    def photo(self, workspace, when):
        with patch("django.utils.timezone.now", return_value=when):
            gallery=Gallery.objects.create(photographer=workspace,name="Synthetic",slug="synthetic")
            capture_creation(K.GALLERY_CREATED,source_id=gallery.pk,workspace_id=workspace.pk)
            photo=GalleryPhoto.objects.create(gallery=gallery,photographer=workspace,
                file="synthetic.jpg",file_size=10,original_name="synthetic.jpg",status=GalleryPhoto.Status.COMPLETED)
            capture_creation(K.UPLOAD_FINALIZED,source_id=photo.pk,workspace_id=workspace.pk)
            return photo

    def readings(self,period):
        return {r.key:r for r in growth_readings(period)}

    def test_signup_and_existing_entry_are_distinct_and_replay_safe(self):
        user=create_photographer_account(SignupPayload("Synthetic","Owner","iw14-signup@example.test","test-password"))
        workspace=user.photographer_profile
        self.assertEqual(ProductEvent.objects.get(workspace=workspace).kind,K.WORKSPACE_SIGNUP)
        create_photographer_workspace(user)
        self.assertEqual(ProductEvent.objects.filter(workspace=workspace).count(),1)
        with self.assertRaises(ValidationError):
            capture_creation(K.WORKSPACE_ENABLED,source_id=workspace.pk,workspace_id=workspace.pk)
        self.entry("iw14-existing@example.test",timezone.now())
        self.assertEqual(ProductEvent.objects.filter(kind=K.WORKSPACE_ENABLED).count(),1)

    def test_failed_or_cross_workspace_upload_is_not_success(self):
        one=self.entry("iw14-one@example.test",timezone.now())
        other=self.entry("iw14-other@example.test",timezone.now())
        photo=self.photo(one,timezone.now())
        with self.assertRaises(ValidationError):
            capture_creation(K.UPLOAD_FINALIZED,source_id=photo.pk,workspace_id=other.pk)
        GalleryPhoto.objects.filter(pk=photo.pk).update(status=GalleryPhoto.Status.FAILED)
        with self.assertRaises(ValidationError):
            capture_creation(K.UPLOAD_FINALIZED,source_id=photo.pk,workspace_id=one.pk)
        self.assertEqual(ProductEvent.objects.filter(kind=K.UPLOAD_FINALIZED).count(),1)

    def test_mature_reconciled_cohort_zero_missing_and_ratio(self):
        start=self.day(17)
        period=Period(start,start+timedelta(days=1))
        one=self.entry("iw14-activated@example.test",start+timedelta(hours=1))
        self.entry("iw14-inactive@example.test",start+timedelta(hours=2))
        self.photo(one,start+timedelta(days=2))
        process_pending()
        self.assertIsNone(reconcile_activation(period))
        with override_settings(IW14_SYNTHETIC_COVERAGE_START=start.date()):
            self.assertEqual(reconcile_activation(period),(2,1))
            values=self.readings(period)
            self.assertEqual(values["growth.activation_rate"].value,Decimal("50"))
            self.assertEqual(values["growth.activation_cohort_size"].value,2)
            self.assertIsNone(values["growth.paid_conversion_rate"].value)
            immature=Period(self.day(2),self.day(1))
            self.assertIsNone(reconcile_activation(immature))
            empty=Period(start-timedelta(days=1),start)
            with override_settings(IW14_SYNTHETIC_COVERAGE_START=empty.start.date()):
                values=self.readings(empty)
                self.assertEqual(values["growth.activation_cohort_size"].value,0)
                self.assertIsNone(values["growth.activation_rate"].value)
            ProductEvent.objects.filter(kind=K.UPLOAD_FINALIZED).delete()
            self.assertIsNone(reconcile_activation(period))
            self.assertIsNone(self.readings(period)["growth.activation_rate"].value)

    def test_window_distinct_and_old_creation_semantics(self):
        start=self.day(3)
        workspace=self.entry("iw14-usage@example.test",start+timedelta(hours=1))
        photo=self.photo(workspace,start+timedelta(hours=2))
        with patch("django.utils.timezone.now",return_value=start+timedelta(days=1,hours=2)):
            another=GalleryPhoto.objects.create(gallery=photo.gallery,photographer=workspace,
                file="second.jpg",file_size=10,original_name="second.jpg",status=GalleryPhoto.Status.COMPLETED)
            capture_creation(K.UPLOAD_FINALIZED,source_id=another.pk,workspace_id=workspace.pk)
        process_pending()
        values=self.readings(Period(start,start+timedelta(days=2)))
        self.assertEqual(values["growth.observed_upload_workspaces"].value,1)
        self.assertEqual(values["growth.observed_finalized_uploads"].value,2)
        self.assertEqual(values["growth.observed_events"].value,1)
        self.assertEqual(values["growth.observed_active_workspaces_30d"].value,1)
        self.assertIsNone(values["growth.active_workspaces_30d"].value)

"""IW14 A source, identity, replay, projection, authorization and metric contracts."""
from datetime import datetime, time, timedelta, timezone as utc_timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.clients.models import Client, Lead
from apps.galleries.models import Gallery

from .intelligence_contracts import Period, REGISTRY, authorize
from .intelligence_snapshots import sync_registry, _publish, read_snapshot
from .iw14_contracts import GROWTH_KEYS
from .iw14_events import LEASE, capture_creation, process_pending, process_scheduled_batch
from .iw14_metrics import growth_readings
from .iw14_models import ProductEvent, ProductEventKind, ProductWorkspaceDay
from .models import Department, EmployeeProfile, InternalRole, MetricAggregationLease, MetricAggregationRun

User = get_user_model()


def prior_day():
    start = datetime.combine(timezone.now().astimezone(utc_timezone.utc).date()-timedelta(days=1),
                             time.min, tzinfo=utc_timezone.utc)
    return Period(start, start+timedelta(days=1))


@override_settings(IW14_EVENT_CAPTURE_ENABLED=True, IW14_EVENT_PROCESSING_ENABLED=True)
class IW14FoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw14-admin@example.test")
        cls.owner = User.objects.create_user(email="iw14-owner@example.test")
        cls.other = User.objects.create_user(email="iw14-other@example.test")
        cls.workspace = PhotographerProfile.objects.create(user=cls.owner, slug="iw14-owner")
        cls.other_workspace = PhotographerProfile.objects.create(user=cls.other, slug="iw14-other")
        for code in ("executive", "customer-support"):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name="IW14 "+code, code="iw14-"+code, department=department)
            user = User.objects.create_user(email=f"iw14-{code}@example.test", email_verified=True,
                                          account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, department=department, role=role,
                                           employee_id="IW14-"+code, status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, code.replace("-", "_"), user)

    def lead(self, workspace=None, day=None):
        row = Lead.objects.create(photographer=workspace or self.workspace, first_name="Synthetic")
        if day:
            Lead.objects.filter(pk=row.pk).update(created_at=day)
        return row

    def capture(self, source, workspace=None, kind=ProductEventKind.LEAD_CREATED):
        return capture_creation(kind, source_id=source.pk, workspace_id=(workspace or self.workspace).pk)

    def readings(self, period=None):
        return {r.key:r for r in growth_readings(period or prior_day())}

    def test_disabled_and_non_test_settings_never_capture_or_project(self):
        lead = self.lead()
        with override_settings(IW14_EVENT_CAPTURE_ENABLED=False, IW14_EVENT_PROCESSING_ENABLED=False):
            self.assertIsNone(self.capture(lead))
            self.assertEqual(process_pending()["status"], "disabled")
        with override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False):
            self.assertIsNone(self.capture(lead))
            self.assertEqual(process_scheduled_batch()["status"], "disabled")
        self.assertFalse(ProductEvent.objects.exists())

    def test_source_scope_and_replay(self):
        lead = self.lead()
        first = self.capture(lead)
        self.assertEqual(first.pk, self.capture(lead).pk)
        self.assertEqual(ProductEvent.objects.count(), 1)
        self.assertEqual(len(first.source_digest), 64)
        self.assertEqual(first.workspace_id, self.workspace.pk)
        with self.assertRaises(ValidationError):
            self.capture(lead, self.other_workspace)
        with self.assertRaises(ValidationError):
            self.capture(lead, kind="unapproved.event")
        with self.assertRaises(ValidationError):
            capture_creation(ProductEventKind.LEAD_CREATED, source_id=True, workspace_id=self.workspace.pk)
        with self.assertRaises(ValidationError):
            capture_creation(ProductEventKind.LEAD_CREATED, source_id=2**63, workspace_id=self.workspace.pk)
        self.assertEqual(ProductEvent.objects.count(), 1)

    def test_all_allowlisted_sources_and_workspace_day_dedup(self):
        when = prior_day().start + timedelta(hours=2)
        lead = self.lead(day=when)
        client = Client.objects.create(photographer=self.workspace, first_name="Synthetic")
        gallery = Gallery.objects.create(photographer=self.workspace, name="Synthetic", slug="iw14-gallery")
        Client.objects.filter(pk=client.pk).update(created_at=when)
        Gallery.objects.filter(pk=gallery.pk).update(created_at=when)
        self.capture(lead)
        self.capture(client, kind=ProductEventKind.CLIENT_CREATED)
        self.capture(gallery, kind=ProductEventKind.GALLERY_CREATED)
        self.capture(self.lead(workspace=self.other_workspace, day=when), self.other_workspace)
        self.assertEqual(process_pending(limit=2)["processed"], 2)
        self.assertIsNone(self.readings()["growth.observed_events"].value)
        self.assertEqual(process_pending()["processed"], 2)
        self.assertEqual(process_pending()["processed"], 0)
        readings = self.readings()
        self.assertEqual(readings["growth.observed_events"].value, 4)
        self.assertEqual(readings["growth.observed_workspace_days"].value, 2)
        self.assertEqual(ProductWorkspaceDay.objects.count(), 4)
        self.assertIsNone(readings["growth.active_workspaces_30d"].value)
        self.assertIsNone(readings["growth.activation_rate"].value)

    def test_projection_mismatch_fails_closed(self):
        self.capture(self.lead(day=prior_day().start))
        process_pending()
        self.assertEqual(self.readings()["growth.observed_events"].value, 1)
        ProductWorkspaceDay.objects.update(event_count=2)
        self.assertIsNone(self.readings()["growth.observed_events"].value)
        self.assertIsNone(self.readings()["growth.observed_workspace_days"].value)

    def test_empty_and_out_of_range_are_not_zero(self):
        process_pending()
        self.assertTrue(all(r.status == "unavailable" for r in self.readings().values()))
        for when in (timezone.now()+timedelta(days=1), timezone.now()-timedelta(days=9)):
            with self.assertRaises(ValidationError):
                self.capture(self.lead(day=when))
        for limit in (0, 501, True):
            with self.assertRaises(ValidationError):
                process_pending(limit=limit)

    def test_capture_rollback_and_processing_failure_recovery(self):
        lead = self.lead(day=prior_day().start)
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.capture(lead)
            raise RuntimeError("synthetic rollback")
        self.assertFalse(ProductEvent.objects.exists())
        event = self.capture(lead)
        with patch("apps.internal_ops.iw14_events._invalidate_snapshots", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                process_scheduled_batch()
        event.refresh_from_db()
        self.assertIsNone(event.projected_at)
        self.assertFalse(ProductWorkspaceDay.objects.exists())
        self.assertEqual(MetricAggregationLease.objects.get(pk=LEASE).last_error_code, "projection_failed")
        self.assertEqual(process_scheduled_batch()["processed"], 1)
        self.assertEqual(process_scheduled_batch()["processed"], 0)
        self.assertEqual(ProductWorkspaceDay.objects.get().event_count, 1)
        self.assertEqual(MetricAggregationLease.objects.get(pk=LEASE).last_error_code, "")

    def test_published_observation_is_invalidated_by_late_event(self):
        period = prior_day()
        self.capture(self.lead(day=period.start))
        process_pending()
        definitions = sync_registry()
        run = MetricAggregationRun.objects.create(requested_start=period.start, requested_end=period.end,
            status=MetricAggregationRun.Status.SUCCEEDED, finished_at=timezone.now())
        with transaction.atomic():
            _publish(run, definitions, tuple(r for r in growth_readings(period)
                                            if r.key in ("growth.observed_events","growth.observed_workspace_days")),
                     period, timezone.now())
        self.assertEqual(read_snapshot(self.admin, "growth.observed_events", period)[0]["value"], 1)
        self.capture(self.lead(day=period.start+timedelta(hours=1)))
        process_pending()
        self.assertEqual(read_snapshot(self.admin, "growth.observed_events", period)[0]["status"], "stale")
        self.assertEqual(self.readings()["growth.observed_events"].value, 2)

    def test_versioned_registry_and_fresh_authorization(self):
        definitions = sync_registry()
        self.assertTrue(set(GROWTH_KEYS).issubset(definitions))
        self.assertEqual(REGISTRY["subscription.mrr"].version, definitions["subscription.mrr"].version)
        self.assertEqual(authorize(self.admin, "growth.observed_events").key, "growth.observed_events")
        self.assertEqual(authorize(self.executive, "growth.observed_events").key, "growth.observed_events")
        for actor in (self.owner, self.customer_support):
            with self.assertRaises(PermissionDenied):
                authorize(actor, "growth.observed_events")
        User.objects.filter(pk=self.executive.pk).update(email_verified=False)
        with self.assertRaises(PermissionDenied):
            authorize(self.executive, "growth.observed_events")
        with self.assertRaises(PermissionDenied):
            read_snapshot(self.owner, "growth.observed_events", prior_day())

    def test_database_constraints_and_private_schema(self):
        lead = self.lead()
        first = self.capture(lead)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductEvent.objects.create(workspace=self.workspace, kind=first.kind, occurred_at=first.occurred_at,
                                        source_digest=first.source_digest)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductEvent.objects.create(workspace=self.workspace, kind="api.unknown", occurred_at=timezone.now(),
                                        source_digest="0"*64)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductWorkspaceDay.objects.create(workspace=self.workspace, day=prior_day().start.date(),
                                               kind=first.kind, event_count=0, updated_at=timezone.now())
        self.assertEqual({field.name for field in ProductEvent._meta.fields},
                         {"id","workspace","kind","schema_version","policy_version","source_digest",
                          "occurred_at","received_at","projected_at"})

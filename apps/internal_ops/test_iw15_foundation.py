from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, IntegrityError
from django.test import TestCase, override_settings
from django.utils import timezone

from .access import Capability
from .intelligence_contracts import Period, REGISTRY
from .models import Department, InternalRole, EmployeeProfile, InternalAuditEvent
from .reporting.models import ReportRequest, ReportRun
from .reporting.permissions import catalog, authorize_report
from .reporting.periods import window, bucket_chunks, comparison
from .reporting.projections import evidence
from .reporting.registry import REPORTS
from .reporting.services import request_report, cancel_request, get_request

User = get_user_model()

def period(n=7):
    end = timezone.now().astimezone(utc.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return Period(end-timedelta(days=n), end)

@override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
class ReportingFoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw15-admin@example.test", email_verified=True,
                                                   account_status=User.AccountStatus.ACTIVE)
        cls.other = User.objects.create_superuser(email="iw15-other@example.test", email_verified=True,
                                                   account_status=User.AccountStatus.ACTIVE)
        for code in ("executive", "finance", "customer-support", "trust-safety", "human-resources"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name="IW15 "+code, code="iw15-"+code, department=dept)
            user = User.objects.create_user(email=f"iw15-{code}@example.test", email_verified=True,
                                            account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, department=dept, role=role,
                employee_id="IW15-"+code, status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, code.replace("-", "_"), user)
        cls.customer = User.objects.create_user(email="iw15-customer@example.test", email_verified=True)

    def request(self, user=None, key="GR01", **kwargs):
        return request_report(user or self.admin, key, period(), token=kwargs.pop("token", uuid4()),
                              format=kwargs.pop("format", "pdf"), **kwargs)

    def test_registry(self):
        self.assertEqual(len(REPORTS), 32)
        for report in REPORTS.values():
            self.assertGreater(report.version, 0)
            self.assertLessEqual(set(report.dependencies), set(REGISTRY))
        self.assertIn("TS01", {r.key for r in catalog(self.admin)})
        self.assertFalse(REPORTS["TS01"].formats)

    def test_explicit_access_and_source_permissions(self):
        self.assertIn("GR01", {r.key for r in catalog(self.customer_support)})
        self.assertIn("GR02", {r.key for r in catalog(self.executive)})
        self.assertIn("TS01", {r.key for r in catalog(self.trust_safety)})
        for user, key in ((self.finance, "GR01"), (self.customer_support, "GR02"),
                          (self.executive, "OP05"), (self.finance, "FN04"),
                          (self.customer, "GR01"), (self.human_resources, "GR01"),
                          (self.executive, "TS01")):
            with self.subTest(key=key), self.assertRaises(PermissionDenied):
                authorize_report(user, key)

    def test_export_is_separate_from_read_and_admission(self):
        authorize_report(self.executive, "GR01", Capability.REPORTING_GENERATE)
        with self.assertRaises(PermissionDenied):
            authorize_report(self.executive, "GR01", Capability.REPORTING_EXPORT)
        authorize_report(self.admin, "GR01", Capability.REPORTING_EXPORT)

    def test_atomic_admission_audit_failure(self):
        with patch("apps.internal_ops.reporting.services._audit", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(RuntimeError):
                self.request()
        self.assertFalse(ReportRequest.objects.exists())

    def test_closed_and_bounded_periods(self):
        p = period(92)
        self.assertEqual([len(x) for x in bucket_chunks(p)], [91, 1])
        self.assertEqual(comparison(p).end, p.start)
        for invalid in (period(93), Period(p.start+timedelta(hours=1), p.end),
                        Period(p.end, p.end+timedelta(days=2))):
            with self.assertRaises(ValidationError):
                window(invalid)

    def test_admission_is_disabled_outside_isolated_settings(self):
        with override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False):
            with self.assertRaises(PermissionDenied):
                self.request()
        self.assertFalse(ReportRequest.objects.exists())

    def test_idempotency_audit_and_parameter_collision(self):
        token = uuid4()
        row = self.request(token=token)
        self.assertEqual(row.pk, self.request(token=token).pk)
        with self.assertRaises(ValidationError):
            self.request(token=token, format="csv")
        self.assertEqual(ReportRequest.objects.count(), 1)
        self.assertEqual(InternalAuditEvent.objects.filter(action="iw15.report.request").count(), 1)
        self.assertFalse(ReportRun.objects.exists())

    def test_input_validation(self):
        for kwargs in ({"format": "html"}, {"currency": "USD"}, {"token": "bad"}):
            with self.assertRaises(ValidationError):
                self.request(**kwargs)
        with self.assertRaises(ValidationError):
            self.request(key="FN04", currency="XXX")

    def test_owner_isolation_revocation_and_cancellation(self):
        row = self.request(self.executive)
        with self.assertRaises(PermissionDenied):
            get_request(self.other, row.pk)
        with self.assertRaises(PermissionDenied):
            cancel_request(self.other, row.pk)
        self.assertEqual(cancel_request(self.executive, row.pk).status, "cancelled")
        cancel_request(self.executive, row.pk)
        self.assertEqual(InternalAuditEvent.objects.filter(action="iw15.report.cancel").count(), 1)
        User.objects.filter(pk=self.executive.pk).update(required_password_reset=True)
        with self.assertRaises(PermissionDenied):
            get_request(self.executive, row.pk)

    def test_database_constraints(self):
        row = self.request()
        ReportRun.objects.create(request=row, attempt=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReportRun.objects.create(request=row, attempt=2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReportRequest.objects.filter(pk=row.pk).update(status="cancelled")
        with self.assertRaises(ValidationError):
            cancel_request(self.admin, row.pk)

    def test_snapshot_adapter_omits_missing_values_and_blocks_unauthorized(self):
        p = period(2)
        output = evidence(self.admin, "GR01", p)
        self.assertEqual(len(output["daily"]), 2 * len(REPORTS["GR01"].metrics))
        self.assertEqual({r.key for r in output["daily"]}, set(REPORTS["GR01"].metrics))
        self.assertTrue(all(r.status == "unavailable" and r.value is None for r in output["daily"]))
        with self.assertRaises(PermissionDenied):
            evidence(self.customer_support, "GR02", p)

    def test_zero_and_stale_snapshot_evidence_are_distinct(self):
        p = period(1)
        def load(user, keys, buckets, currency=None):
            return {(key, p.start, ""): {"value": Decimal(0),
                "status": "stale" if key == "customer.registrations" else "measured",
                "run_id": 1, "calculated_at": timezone.now()} for key in keys}
        with patch("apps.internal_ops.reporting.projections.load_bounded_history", side_effect=load):
            result = evidence(self.admin, "GR01", p)
        self.assertEqual({r.status for r in result["daily"]}, {"measured", "stale"})
        self.assertTrue(all(r.value == 0 and r.run_id == 1 for r in result["daily"]))

    def test_cohort_adapter_suppresses_all_linked_values(self):
        p = period(1)
        def load(user, keys, buckets, currency=None):
            return {(key, p.start, ""): {"value": Decimal(2 if key.endswith("cohort_size") else 1),
                "status": "measured", "run_id": 1, "calculated_at": timezone.now()} for key in keys}
        with patch("apps.internal_ops.reporting.projections.load_bounded_history", side_effect=load):
            result = evidence(self.admin, "GR02", p)
        linked = {"growth.activation_rate", "growth.activated_workspaces", "growth.activation_cohort_size"}
        self.assertFalse(any(r.key in linked for r in result["daily"]))
        protected = [r for r in result["exact"] if r.key in linked]
        self.assertEqual({r.key for r in protected}, linked)
        self.assertTrue(all(r.status == "suppressed" and r.value is None and r.run_id is None
                            for r in protected))

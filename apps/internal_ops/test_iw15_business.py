"""Batch B: real snapshot parity, protected report projection and comparisons."""
from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from .access import Capability
from .customer_segments import SEGMENTS, VERSION, segment_report
from .intelligence_contracts import Period, REGISTRY
from .intelligence_history import summarize, load_bounded_history
from .models import (CustomerSegmentSnapshot, Department, EmployeeProfile, InternalRole,
                     MetricDefinition, MetricAggregationRun, MetricSnapshot)
from .reporting.business import default_period, preview, SEGMENT_KEYS
from .reporting.registry import REPORTS
from .reporting.permissions import catalog
from .reporting.models import ReportRequest
from .reporting.services import get_request

User = get_user_model()
DAY = timedelta(days=1)

def day_end():
    return timezone.now().astimezone(utc.utc).replace(hour=0, minute=0, second=0, microsecond=0)

def window(n=2):
    end = day_end()
    return Period(end-n*DAY, end)

@override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
class BusinessReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw15b-admin@example.test")
        for code in ("executive", "customer-support", "finance"):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name="IW15B "+code, code="iw15b-"+code, department=department)
            actor = User.objects.create_user(email=f"iw15b-{code}@example.test", email_verified=True,
                                            account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=actor, department=department, role=role,
                                           employee_id="IW15B-"+code, status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, code.replace("-", "_"), actor)

    def write(self, start, values, *, end=None, run=None, stale=False, run_status="succeeded"):
        end = end or start+DAY
        observed = end-timedelta(minutes=5)
        run = run or MetricAggregationRun.objects.create(requested_start=start, requested_end=end,
                    status=run_status, finished_at=observed)
        for key, value in values.items():
            contract=REGISTRY[key]
            definition,_=MetricDefinition.objects.get_or_create(key=key, version=contract.version,
                                                               defaults=contract.metadata())
            MetricSnapshot.objects.create(definition=definition, run=run, period_start=start, period_end=end,
                    dimension="", value=value, calculated_at=observed, status="measured" if value is not None
                    else "unavailable", refresh_failed_at=observed if stale else None)
        return run

    def metric(self, key, metric, period=None, actor=None):
        result=preview(actor or self.admin, key, period or window())
        return next(row for row in result.metrics if row.key==metric)

    def test_catalog_and_source_boundary(self):
        keys = {report.key for report in catalog(self.customer_support)}
        self.assertIn("GR05", keys)
        self.assertIn("GR01", keys)
        self.assertNotIn("GR02", keys)
        with patch("apps.internal_ops.reporting.projections.load_bounded_history") as load:
            for actor, key in ((self.customer_support,"GR02"), (self.finance,"GR05"), (self.admin,"FN01")):
                with self.assertRaises(PermissionDenied):
                    preview(actor,key,window())
            load.assert_not_called()

    def test_complete_flow_and_previous_period_parity(self):
        p=window()
        key="customer.registrations"
        for i,v in enumerate((2,3,4,6)):
            self.write(p.start-2*DAY+i*DAY,{key:v})
        m=self.metric("GR01",key,p)
        self.assertEqual(m.current.value, summarize(self.admin,key,p)["value"])
        self.assertEqual(m.current.value,10)
        self.assertEqual(m.previous.value,5)
        self.assertEqual(m.absolute_change,5)
        self.assertEqual(m.relative_change_percent,100)
        self.assertEqual([t.observation.value for t in m.trend],[4,6])
        self.assertEqual(len(m.current.run_ids),2)

    def test_incomplete_zero_and_stale_are_not_conflated(self):
        p=window()
        self.write(p.start,{"customer.registrations":0,"customer.new_clients":3})
        self.write(p.start+DAY,{"customer.new_clients":4},stale=True)
        report=preview(self.admin,"GR01",p)
        by_key={m.key:m for m in report.metrics}
        self.assertEqual(by_key["customer.registrations"].current.status,"unavailable")
        self.assertIsNone(by_key["customer.registrations"].absolute_change)
        self.assertEqual(by_key["customer.registrations"].trend[0].observation.value,0)
        self.assertEqual(by_key["customer.new_clients"].current.value,7)
        self.assertEqual(by_key["customer.new_clients"].current.status,"stale")
        self.assertIsNone(by_key["customer.new_clients"].relative_change_percent)

    def test_zero_prior_denominator_keeps_absolute_change_only(self):
        p=window(1)
        self.write(p.start-DAY,{"customer.registrations":0})
        self.write(p.start,{"customer.registrations":4})
        row=self.metric("GR01","customer.registrations",p)
        self.assertEqual(row.absolute_change,4)
        self.assertIsNone(row.relative_change_percent)

    def test_stock_uses_last_closed_day_only(self):
        p=window()
        self.write(p.start,{"customer.registered":101})
        self.write(p.start+DAY,{"customer.registered":105})
        m=self.metric("EX01","customer.registered",p,self.executive)
        self.assertEqual(m.current.value,105)
        self.assertEqual(m.current.method,"last_day_observation")
        self.assertIsNone(m.previous.value)

    def test_weighted_ratio_not_average_of_daily_ratios(self):
        p=window()
        self.write(p.start,{"system.public_healthy_minutes":10,"system.public_observed_minutes":20})
        self.write(p.start+DAY,{"system.public_healthy_minutes":80,"system.public_observed_minutes":80})
        m=self.metric("EX01","system.public_availability",p)
        self.assertEqual(m.current.value,Decimal("90"))
        self.assertEqual(m.current.value,summarize(self.admin,"system.public_availability",p)["value"])
        self.assertEqual([t.observation.value for t in m.trend],[50,100])
        self.assertEqual(len(m.current.run_ids),2)

    def test_unpaired_weighted_evidence_fails_closed(self):
        p=window(1)
        self.write(p.start,{"system.public_healthy_minutes":10})
        self.write(p.start,{"system.public_observed_minutes":20})
        m=self.metric("EX01","system.public_availability",p)
        self.assertEqual(m.current.status,"unavailable")
        self.assertIsNone(m.current.value)
        self.assertEqual(m.current.run_ids,())

    def test_exact_window_distinct_never_sums_daily(self):
        p=window()
        key="growth.observed_gallery_workspaces"
        self.write(p.start,{key:10})
        self.write(p.start+DAY,{key:11})
        self.assertIsNone(self.metric("GR03",key,p).current.value)
        self.write(p.start,{key:12},end=p.end)
        row=self.metric("GR03",key,p)
        self.assertEqual(row.current.value,12)
        self.assertEqual(row.current.method,"exact_window_distinct")
        self.assertEqual([t.observation.value for t in row.trend],[10,11])

    def test_protected_family_no_daily_or_comparison_bypass(self):
        p=window()
        num,den="growth.activated_workspaces","growth.activation_cohort_size"
        self.write(p.start,{num:1,den:2})
        self.write(p.start+DAY,{num:10,den:20})
        self.write(p.start,{num:11,den:22},end=p.end)
        self.write(p.start-2*DAY,{num:5,den:10})
        self.write(p.start-DAY,{num:5,den:10})
        family={"growth.activation_rate",num,den}
        for row in preview(self.admin,"GR02",p).metrics:
            if row.key not in family:
                continue
            self.assertEqual(row.current.status,"suppressed")
            self.assertIsNone(row.current.value)
            self.assertEqual(row.current.run_ids,())
            self.assertIsNone(row.current.coverage)
            self.assertEqual(row.trend,())
            self.assertIsNone(row.absolute_change)
            self.assertEqual(row.previous.status,"measured")
        ex=self.metric("EX01","growth.activation_rate",p)
        self.assertEqual(ex.current.status,"suppressed")
        self.assertIsNone(ex.absolute_change)

    def test_cohort_exact_contradiction_and_unverified_conversion(self):
        p=window()
        num,den="growth.activated_workspaces","growth.activation_cohort_size"
        self.write(p.start,{num:5,den:10})
        self.write(p.start+DAY,{num:6,den:10})
        self.write(p.start,{num:12,den:20},end=p.end)
        self.assertIsNone(self.metric("GR02","growth.activation_rate",p).current.value)
        self.assertIsNone(self.metric("GR02","growth.paid_conversion_rate",p).current.value)

    def test_marketplace_provenance_and_unavailable_search(self):
        p=window(1)
        self.write(p.start,{"growth.observed_marketplace_bookings":5,
                            "growth.observed_marketplace_acknowledgements":3})
        report=preview(self.admin,"GR06",p)
        values={m.key:m.current.value for m in report.metrics}
        self.assertEqual(values["growth.observed_marketplace_bookings"],5)
        self.assertIsNone(values["growth.marketplace_search_conversion_rate"])
        self.assertIsNone(values["growth.marketplace_liquidity_rate"])

    def segment_fixture(self, *, small=False, stale=False):
        now=timezone.now()
        counts={k:0 for k in SEGMENTS}
        counts.update(client_only=10 if not small else 2,photographer_only=20,dual_profile=10,
                      membership_only=0,new_30d=10,onboarding_7d=10,onboarding_incomplete=10)
        CustomerSegmentSnapshot.objects.update_or_create(version=VERSION,defaults={
            "calculated_at":now,"refresh_failed_at":now if stale else None,
            "payload":{"day":now.astimezone(utc.utc).date().isoformat(),
                       "population":sum(counts[k] for k in ("client_only","photographer_only","dual_profile","membership_only")),
                       "counts":counts}})

    def test_segments_current_only_parity_and_known_zero(self):
        self.segment_fixture()
        report=preview(self.customer_support,"GR05",window())
        self.assertIsNone(report.previous_period)
        source={c["key"]:c["value"] for c in segment_report(self.customer_support)["segments"]}
        self.assertEqual({m.key:m.value for m in report.segments.metrics},{k:source[k] for k in SEGMENT_KEYS})
        self.assertEqual(report.segments.status,"measured")
        self.assertEqual(report.metrics,())
        past=Period(day_end()-3*DAY,day_end()-DAY)
        historical=preview(self.customer_support,"GR05",past)
        self.assertEqual(historical.segments.status,"unavailable")
        self.assertTrue(all(m.value is None for m in historical.segments.metrics))

    def test_segment_small_group_suppression_and_staleness(self):
        self.segment_fixture(small=True)
        report=preview(self.customer_support,"GR05",window())
        self.assertEqual(report.segments.status,"suppressed")
        self.assertIsNone(report.segments.observed_at)
        self.assertTrue(all(m.value is None for m in report.segments.metrics))
        self.segment_fixture(stale=True)
        self.assertEqual(preview(self.customer_support,"GR05",window()).segments.status,"stale")

    def test_calendar_presets_and_92_day_bounded_reads(self):
        stamp=datetime(2026,10,5,tzinfo=utc.utc)
        q=default_period("EX03",now=stamp)
        month=default_period("EX02",now=stamp)
        self.assertEqual((q.end-q.start).days,92)
        self.assertEqual(month.start,datetime(2026,9,1,tzinfo=utc.utc))
        with patch("apps.internal_ops.reporting.projections.load_bounded_history",wraps=load_bounded_history) as load:
            report=preview(self.admin,"EX03",q)
        self.assertEqual(report.previous_period.end,q.start)
        self.assertEqual((report.previous_period.end-report.previous_period.start).days,92)
        self.assertEqual(sorted(len(c.args[2]) for c in load.call_args_list),[1,1,1,1,91,91])

    def test_prior_definition_request_and_revoked_actor_denied(self):
        p=window()
        row=ReportRequest.objects.create(owner=self.executive,token=uuid4(),report_key="GR01",
                                        definition_version=1,period_start=p.start,period_end=p.end,format="pdf")
        self.assertEqual(REPORTS["GR01"].version,2)
        with self.assertRaises(PermissionDenied):
            get_request(self.executive,row.pk)
        User.objects.filter(pk=self.executive.pk).update(required_password_reset=True)
        with self.assertRaises(PermissionDenied):
            preview(self.executive,"EX01",p)

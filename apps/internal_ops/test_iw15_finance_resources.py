"""Batch C acceptance using canonical snapshots and reviewed cost imports."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.billing.models import Plan
from .intelligence_contracts import Period, REGISTRY
from .models import Department, EmployeeProfile, InternalRole, MetricDefinition, MetricAggregationRun, MetricSnapshot
from .reporting.business import default_period
from .reporting.preview import preview
from .reporting.permissions import catalog
from .reporting.projections import evidence
from .reporting.registry import REPORTS, UNVERIFIED_PLATFORM_METRICS
from .test_iw15_business import window

User = get_user_model()
DAY = timedelta(days=1)


@override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
class FinancialResourceReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw15c-admin@example.test")
        for code in ("finance", "customer-support", "ai-operations"):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name="IW15C "+code, code="iw15c-"+code, department=department)
            user = User.objects.create_user(email=f"iw15c-{code}@example.test", email_verified=True,
                                            account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, department=department, role=role,
                    employee_id="IW15C-"+code, status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, code.replace("-", "_"), user)

    def write(self, start, values, *, run=None, stale=False):
        end = start + DAY
        observed = end-timedelta(minutes=5)
        run = run or MetricAggregationRun.objects.create(requested_start=start, requested_end=end,
                    status="succeeded", finished_at=observed)
        for (key, dimension), value in values.items():
            contract = REGISTRY[key]
            definition, _ = MetricDefinition.objects.get_or_create(key=key, version=contract.version,
                                                                  defaults=contract.metadata())
            MetricSnapshot.objects.create(definition=definition, run=run, period_start=start, period_end=end,
                dimension=dimension, value=value, calculated_at=observed,
                status="measured" if value is not None else "unavailable",
                refresh_failed_at=observed if stale else None)
        return run

    def metric(self, report, key, period=None, currency=""):
        return next(m for m in preview(self.admin, report, period or window(1), currency=currency).metrics
                    if m.key == key)

    def test_catalog_and_authoritative_access(self):
        keys = tuple(f"{prefix}{i:02}" for prefix in ("FN", "IR") for i in range(1, 6))
        self.assertTrue(all(REPORTS[k].available and REPORTS[k].version == 2 for k in keys))
        self.assertTrue(set(keys) <= {r.key for r in catalog(self.admin)})
        for actor, key, currency in ((self.customer_support, "IR01", ""), (self.finance, "FN04", "USD"),
                                      (self.customer_support, "FN05", ""), (self.ai_operations, "FN01", "USD")):
            with self.assertRaises(PermissionDenied):
                preview(actor, key, window(1), currency=currency)
        self.assertEqual(preview(self.ai_operations, "IR03", window(1)).definition.key, "IR03")
        self.assertEqual(preview(self.finance, "FN02", window(1), currency="USD").definition.key, "FN02")
        self.assertIn("IR05", {r.key for r in catalog(self.finance)})
        for key, currency in (("FN04", ""), ("IR05", "xxx"), ("IR03", "USD"), ("GR01", "USD")):
            with self.assertRaises(ValidationError):
                preview(self.admin, key, window(1), currency=currency)

    def test_unverified_billing_evidence_never_promoted(self):
        p = window(1)
        values = {(key, "USD" if REGISTRY[key].unit == "currency" else ""): 1
                  for key in UNVERIFIED_PLATFORM_METRICS}
        self.write(p.start, values)
        for key in ("FN01", "FN02"):
            report = preview(self.admin, key, p, currency="USD")
            for m in report.metrics:
                if m.key in UNVERIFIED_PLATFORM_METRICS:
                    self.assertIsNone(m.current.value)
                    self.assertEqual(m.current.status, "unavailable")
                    self.assertFalse(m.current.run_ids)
                    self.assertTrue(all(t.observation.value is None for t in m.trend))
            rows = evidence(self.admin, key, p, currency="USD")
            self.assertTrue(all(r.value is None for r in rows["daily"] if r.key in UNVERIFIED_PLATFORM_METRICS))

    def test_currency_isolation_and_signed_cash(self):
        p = window(1)
        gross, refund = "finance.gross_payments", "finance.refund_volume"
        self.write(p.start-DAY, {(gross,"USD"): 10, (refund,"USD"): 1})
        self.write(p.start, {(gross,"USD"): 5, (refund,"USD"): 8,
                             (gross,"EUR"): 200, (refund,"EUR"): 20})
        m = self.metric("FN04","finance.net_recorded_cash",p,"USD")
        self.assertEqual((m.current.value,m.previous.value,m.absolute_change),(-3,9,-12))
        self.assertEqual(m.currency,"USD")
        self.assertEqual(m.trend[0].observation.value,-3)
        self.assertEqual(self.metric("FN04","finance.net_recorded_cash",p,"EUR").current.value,180)

    def test_missing_or_unpaired_refunds_fail_closed(self):
        p=window(2)
        gross, refund = "finance.gross_payments", "finance.refund_volume"
        self.write(p.start, {(gross,"USD"): 0,(refund,"USD"): 0})
        self.write(p.start+DAY, {(gross,"USD"): 5})
        self.write(p.start+DAY, {(refund,"USD"): 2})
        m=self.metric("FN04","finance.net_recorded_cash",p,"USD")
        self.assertEqual(m.trend[0].observation.value,0)
        self.assertIsNone(m.trend[1].observation.value)
        self.assertIsNone(m.current.value)
        self.assertIsNone(m.absolute_change)

    def test_plan_distribution_requires_same_capture_and_complete_counts(self):
        p=window(1)
        plan=Plan.objects.create(code="iw15c-plan",name="Current Plan Name")
        self.write(p.start-DAY, {("subscription.active",""): 0, ("subscription.active_by_plan",""): 0})
        self.write(p.start, {("subscription.active",""): 5, ("subscription.active_by_plan",f"plan:{plan.pk}"): 5})
        r=preview(self.admin,"FN03",p)
        self.assertEqual(r.plan_current.status,"measured")
        self.assertEqual(r.plan_current.counts[0].label,"Current Plan Name")
        self.assertEqual(r.plan_current.counts[0].value,5)
        self.assertEqual(r.plan_previous.status,"measured")
        self.assertFalse(r.plan_previous.counts)
        MetricSnapshot.objects.filter(definition__key="subscription.active",period_start=p.start).update(value=6)
        self.assertEqual(preview(self.admin,"FN03",p).plan_current.status,"unavailable")

    def test_cost_provenance_currency_and_missing_not_zero(self):
        from .infrastructure_accounting import import_cost, import_rate
        p=default_period("EX02")
        row={"provider":"backblaze","service":"storage","currency":"USD","period":p.start.strftime("%Y-%m"),
             "evidence_reference":"PRIVATE-IW15C","attested":True,"unit":"gb_month"}
        import_cost(self.admin,{**row,"provenance":"provider_reported","amount":"10.123456","quantity":"5"})
        import_rate(self.admin,{**row,"unit_rate":"0.12345678"})
        import_cost(self.admin,{**row,"provenance":"estimated","quantity":"10"})
        import_cost(self.admin,{**row,"currency":"EUR","provenance":"provider_reported","amount":"0","quantity":"5"})
        r=preview(self.admin,"IR05",p,currency="USD")
        self.assertEqual([c.value for c in r.costs],[Decimal("10.123456"),Decimal("1.234568")])
        self.assertEqual([c.provenance for c in r.costs],["provider_reported","estimated"])
        self.assertNotIn("PRIVATE-IW15C",repr(r))
        eur=preview(self.admin,"IR05",p,currency="EUR")
        self.assertEqual([c.value for c in eur.costs],[0,None])
        self.assertEqual([c.status for c in eur.costs],["measured","unavailable"])
        self.assertTrue(all(c.value is None for c in r.previous_costs))

    def test_physical_inventory_does_not_impute_missing_or_historical_data(self):
        from .storage_inventory import ASSETS
        payload={"status":"Complete","pages":1,"finished":timezone.now(),"stale":False,
                 "assets":[{"label":a.title(),"current_bytes":1,"retained_bytes":2,"current_count":1,"retained_count":1} for a in ASSETS],
                 "current_bytes":len(ASSETS),"retained_bytes":2*len(ASSETS),"observed_bytes":3*len(ASSETS),
                 "counts":{"original_size_mismatches":0,"original_candidates":1,"original_unresolved":0}}
        with patch("apps.internal_ops.storage_inventory.inventory_summary",return_value=payload) as source:
            p=window(1)
            r=preview(self.admin,"IR02",p)
            self.assertEqual(r.inventory.observed_bytes,3*len(ASSETS))
            self.assertEqual(r.inventory.status,"measured")
            payload["assets"][0].pop("current_bytes")
            self.assertIsNone(preview(self.admin,"IR02",p).inventory.observed_bytes)
            source.reset_mock()
            self.assertEqual(preview(self.admin,"IR02",Period(p.start-DAY,p.start)).inventory.status,"unavailable")
            source.assert_not_called()

    def test_resource_stock_and_ledger_units_stay_distinct(self):
        p=window(2)
        self.write(p.start,{("storage.logical_bytes",""): 10,("resource.committed_bytes",""): 11,
                            ("resource.reserved_bytes",""): 7,("ai.settled_units",""): 2})
        self.write(p.start+DAY,{("storage.logical_bytes",""): 20,("resource.committed_bytes",""): 21,
                                ("resource.reserved_bytes",""): 8,("ai.settled_units",""): 3})
        r=preview(self.admin,"IR02",p)
        by_key={m.key:m.current.value for m in r.metrics}
        self.assertEqual(by_key["storage.logical_bytes"],20)
        self.assertEqual(by_key["resource.committed_bytes"],21)
        self.assertEqual(by_key["resource.reserved_bytes"],8)
        self.assertEqual(self.metric("IR03","ai.settled_units",p).current.value,5)

    def test_processing_duration_weighted_by_canonical_counts(self):
        p=window(2)
        self.write(p.start,{("ai.processing_total_seconds",""): 20,("ai.processing_count",""): 2})
        self.write(p.start+DAY,{("ai.processing_total_seconds",""): 160,("ai.processing_count",""): 8})
        m=self.metric("IR04","ai.processing_seconds",p)
        self.assertEqual(m.current.value,18)
        self.assertEqual([t.observation.value for t in m.trend],[10,20])

    def test_cost_request_requires_explicit_supported_currency(self):
        from .reporting.services import request_report
        p=window(1)
        with self.assertRaises(ValidationError):
            request_report(self.admin,"IR05",p,token=uuid4(),format="pdf")
        row=request_report(self.admin,"IR05",p,token=uuid4(),format="pdf",currency="USD")
        self.assertEqual(row.currency,"USD")
        self.assertEqual(row.definition_version,2)

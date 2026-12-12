"""Local comprehensive acceptance; synthetic data, no external services."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User, PhotographerProfile
from apps.billing.models import AIUsageAccount, AIUsagePeriod, AIUsageTransaction
from .models import Department, InternalRole, EmployeeProfile, MetricSnapshot, MetricAggregationRun
from .intelligence_accounting import ai_accounting_diagnostic
from .intelligence_contracts import REGISTRY, Period, authorize
from .intelligence_snapshots import capture, sync_registry, _current_day, read_snapshot
from .intelligence_history import trend


class IntegratedIntelligenceAcceptance(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw511-admin@example.invalid",password="test")
        cls.customer = User.objects.create_user(email="iw511-customer@example.invalid",password="test")
        cls.studio = PhotographerProfile.objects.create(user=cls.customer,slug="iw511-studio")
        cls.defs = sync_registry()
        cls.staff = {}
        for code in ("customer-support","engineering","finance","human-resources","ai-operations","executive"):
            dept,_ = Department.objects.get_or_create(code=code,defaults={"name":code})
            user = User.objects.create_user(email="iw511-"+code+"@example.invalid",password="test",account_status=User.AccountStatus.ACTIVE)
            role = InternalRole.objects.create(name=code,code="iw511-"+code,department=dept)
            EmployeeProfile.objects.create(user=user,employee_id="iw511-"+code,department=dept,role=role,status="active")
            cls.staff[code] = user

    def setUp(self):
        self.now = timezone.now()
        self.day = _current_day(self.now)
        self.period = Period(self.day.start-timedelta(days=1),self.day.start)

    def ledger(self):
        account,_ = AIUsageAccount.objects.get_or_create(photographer=self.studio)
        account.purchased_balance=70
        account.save(update_fields=["purchased_balance"])
        period=AIUsagePeriod.objects.create(account=account,starts_at=self.period.start,
            ends_at=self.day.end,plan_code_snapshot="free",included_consumed=5,
            included_reserved=2,purchased_reserved=0)
        def tx(kind,i,p,parent=None,period_id=period.pk):
            return AIUsageTransaction.objects.create(account=account,period_id=period_id,
                kind=kind,included_units=i,purchased_units=p,related_transaction=parent,
                idempotency_key="iw511-"+kind)
        tx("purchase_grant",0,100,period_id=None)
        reserve=tx("reserve",10,30)
        tx("settle",5,30,reserve)
        tx("release",3,0,reserve)
        return account,period

    def test_ai_equations_match_and_diagnostic_is_read_only(self):
        account,period=self.ledger()
        before=AIUsageTransaction.objects.count()
        result=ai_accounting_diagnostic(self.admin)
        self.assertEqual(result["status"],"equations_match")
        self.assertEqual(AIUsageTransaction.objects.count(),before)
        account.refresh_from_db()
        self.assertEqual(account.purchased_balance,70)
        with self.assertRaises(PermissionDenied):
            ai_accounting_diagnostic(self.staff["finance"])

    def test_ai_drift_and_unknown_adjustment_not_certified(self):
        account,period=self.ledger()
        AIUsageAccount.objects.filter(pk=account.pk).update(purchased_balance=71)
        AIUsagePeriod.objects.filter(pk=period.pk).update(included_reserved=3,included_consumed=6,purchased_reserved=1)
        AIUsageTransaction.objects.create(account=account,kind="adjustment",purchased_units=1,idempotency_key="iw511-adjust")
        result=ai_accounting_diagnostic(self.admin)
        self.assertEqual(result["status"],"unreconciled")
        for key in ("included_reserved_mismatch","included_consumed_mismatch","purchased_reserved_mismatch","purchased_balance_mismatch","unknown_adjustments"):
            self.assertEqual(result[key],1,key)

    def test_all_registry_permissions_match_dashboard_projection(self):
        capture(self.admin,self.period)
        for code,user in self.staff.items():
            self.client.force_login(user)
            response=self.client.get(reverse("internal_ops:dashboard"))
            self.assertEqual(response.status_code,200,code)
            shown={c["key"] for s in response.context["intelligence"]["sections"] for c in s["cards"]}
            for key in shown:
                authorize(user,key)
            for key in ("finance.outstanding","email.accepted","automation.overdue"):
                self.assertNotIn(key,shown,code)
                with self.assertRaises(PermissionDenied):
                    read_snapshot(user,key,self.day)
            self.assertIn("no-store",response["Cache-Control"])
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code,403)

    def test_failed_run_never_rendered(self):
        run=MetricAggregationRun.objects.create(requested_start=self.period.start,requested_end=self.period.end,status="failed")
        MetricSnapshot.objects.create(definition=self.defs["customer.registered"],run=run,
            period_start=self.day.start,period_end=self.day.end,calculated_at=self.now,status="measured",value=999999)
        self.client.force_login(self.admin)
        response=self.client.get(reverse("internal_ops:dashboard"))
        self.assertNotContains(response,"999,999")
        self.assertIsNone(read_snapshot(self.admin,"customer.registered",self.day)[0]["value"])

    def test_publication_rollback_after_write(self):
        capture(self.admin,self.period)
        before=list(MetricSnapshot.objects.order_by("pk").values_list("pk","value","run_id"))
        from .intelligence_snapshots import _publish
        def fail_after_write(*args,**kwargs):
            _publish(*args,**kwargs)
            raise RuntimeError("synthetic post-publication failure")
        with patch("apps.internal_ops.intelligence_snapshots._publish",side_effect=fail_after_write):
            with self.assertRaises(RuntimeError):
                capture(self.admin,self.period)
        self.assertEqual(list(MetricSnapshot.objects.order_by("pk").values_list("pk","value","run_id")),before)
        self.assertTrue(MetricAggregationRun.objects.filter(status="failed").exists())

    def test_capture_read_only_sources_and_no_request_time_collection(self):
        self.client.force_login(self.admin)
        run=capture(self.admin,self.period)
        self.assertEqual(set(run.metricsnapshot_set.values_list("definition__key",flat=True)),set(REGISTRY))
        count=MetricAggregationRun.objects.count()
        with patch("apps.internal_ops.intelligence_snapshots._capture",side_effect=AssertionError("capture on GET")), patch(
            "apps.internal_ops.system_monitoring.run_system_monitoring",side_effect=AssertionError("probe on GET")):
            for days in ("7","30","90"):
                self.assertEqual(self.client.get(reverse("internal_ops:dashboard"),{"days":days}).status_code,200)
        self.assertEqual(MetricAggregationRun.objects.count(),count)

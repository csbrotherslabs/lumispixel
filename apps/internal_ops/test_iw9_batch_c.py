"""Focused IW9 C evidence, versioning, authorization and snapshot acceptance."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Plan, PlanPrice, Subscription, SubscriptionLifecycleEvent
from apps.billing.services import PlanUnavailableError, select_plan
from apps.clients.models import Client, ClientInvoice, CreditApplication, InvoiceCredit, InvoicePayment, PaymentRefund
from apps.dashboard.financial_actions import add_credit, record_payment, use_credit
from .financial_history import history_report
from .intelligence_contracts import Period, REGISTRY, Reading
from .intelligence_finance import financial_readings, _financial_readings
from .intelligence_subscriptions import subscription_intelligence
from .intelligence_snapshots import capture, read_snapshot, sync_registry, _current_day
from .intelligence_reconciliation import reconcile_readings
from .models import Department, EmployeeProfile, InternalRole, MetricDefinition, MetricAggregationRun, MetricSnapshot


def values(readings):
    return {(r.key, r.dimension): r.value for r in readings}


class FinancialIntelligenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="iw9c-admin@example.invalid", password="test-password")
        cls.owner = User.objects.create_user(email="iw9c-owner@example.invalid", password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        cls.studio = PhotographerProfile.objects.create(user=cls.owner, slug="iw9c-studio", onboarding_completed=True)
        cls.customer = Client.objects.create(photographer=cls.studio, first_name="Private photographer customer")
        cls.sub = Subscription.objects.get(photographer=cls.studio)
        for code, attr in (("finance", "finance"), ("customer-support", "support")):
            department, _ = Department.objects.get_or_create(code=code, defaults={"name": code})
            role = InternalRole.objects.create(code="iw9c-"+code, name="IW9 C "+code, department=department)
            user = User.objects.create_user(email=f"iw9c-{code}@example.invalid", password="test-password",
                account_status="active", email_verified=True)
            EmployeeProfile.objects.create(user=user, employee_id="IW9C-"+code, department=department,
                role=role, status="active")
            setattr(cls, attr, user)

    def setUp(self):
        self.now = timezone.now()
        self.day = _current_day(self.now)
        self.yesterday = Period(self.day.start-timedelta(days=1), self.day.start)
        self.period = Period(self.now-timedelta(days=2), self.now)
        self.defs = sync_registry()

    def invoice(self, currency="USD", due=None):
        return ClientInvoice.objects.create(photographer=self.studio, client=self.customer,
            currency=currency, total=Decimal("100"), status="sent", due_date=due)

    def run_record(self, period, status="succeeded"):
        return MetricAggregationRun.objects.create(requested_start=period.start, requested_end=period.end,
            status=status, finished_at=self.now)

    def put(self, key, bucket, value, dimension="", run=None, definition=None, stale=False, calculated_at=None):
        return MetricSnapshot.objects.create(definition=definition or self.defs[key],
            run=run or self.run_record(bucket), dimension=dimension, period_start=bucket.start,
            period_end=bucket.end, calculated_at=calculated_at or (self.now if bucket == self.day else bucket.end-timedelta(minutes=5)),
            refresh_failed_at=self.now if stale else None,
            value=value, status="measured" if value is not None else "unavailable")

    def test_credit_aware_period_flows_and_currency_stock(self):
        usd = self.invoice(due=self.day.start.date()-timedelta(days=1))
        self.invoice("EUR")
        payment, _ = record_payment(self.studio, {"invoice": usd.pk, "client": self.customer.pk,
            "amount": "30", "method": "cash", "submission_key": "paid"}, send_receipt=False)
        credit, _ = add_credit(self.studio, {"invoice": usd.pk, "client": self.customer.pk,
            "amount": "50", "reason": "Service adjustment"})
        use_credit(self.studio, credit.pk, "20", submission_key="applied")
        InvoicePayment.objects.filter(pk=payment.pk).update(paid_at=self.yesterday.start)
        CreditApplication.objects.filter(credit=credit).update(applied_at=self.yesterday.start)
        data = values(financial_readings(self.admin, self.yesterday))
        self.assertEqual(data["finance.gross_payments", "USD"], Decimal("30"))
        self.assertEqual(data["finance.gross_payments", "EUR"], Decimal("0"))
        self.assertEqual(data["finance.applied_credits", "USD"], Decimal("20"))
        self.assertEqual(data["finance.applied_credits", "EUR"], Decimal("0"))
        self.assertNotIn(("finance.applied_credits", "GBP"), data)
        self.assertEqual(data["finance.credit_applications", ""], 1)
        self.assertEqual(data["finance.outstanding", "USD"], Decimal("50"))
        self.assertEqual(data["finance.overdue_value", "USD"], Decimal("50"))
        self.assertEqual(data["finance.undated_value", "EUR"], Decimal("100"))
        self.assertIsNone(data["finance.platform_revenue", ""])
        # A boundary application remains part of current stock, not yesterday's flow.
        CreditApplication.objects.filter(credit=credit).update(applied_at=self.yesterday.end)
        data = values(financial_readings(self.admin, self.yesterday))
        self.assertEqual(data["finance.applied_credits", "USD"], Decimal("0"))
        self.assertEqual(data["finance.outstanding", "USD"], Decimal("50"))

    @override_settings(EMAIL_RECONCILIATION_START="")
    def test_integrity_failure_suppresses_monetary_snapshots_but_reports_findings(self):
        invoice = self.invoice()
        InvoiceCredit.objects.create(photographer=self.studio, invoice=invoice, amount=50,
            original_amount=50, remaining_amount=20, status="draft")
        data = values(_financial_readings(self.period, include_reconciliation=True))
        self.assertIsNone(data["finance.applied_credits", ""])
        self.assertIsNone(data["finance.outstanding", ""])
        self.assertGreater(data["finance_reconciliation.failed_checks", ""], 0)
        self.assertGreater(data["finance_reconciliation.findings", ""], 0)
        self.assertIsNone(data["finance_reconciliation.missing_invoice_email", ""])
        capture(self.admin, self.yesterday)
        self.assertGreater(read_snapshot(self.finance, "finance_reconciliation.failed_checks", self.day)[0]["value"], 0)
        self.assertIsNone(read_snapshot(self.admin, "finance.outstanding", self.day)[0]["value"])
        with self.assertRaises(PermissionDenied):
            read_snapshot(self.finance, "finance.outstanding", self.day)

    def test_subscription_events_and_provider_readiness_are_not_revenue(self):
        pro = Plan.objects.get(code="pro")
        PlanPrice.objects.filter(plan=pro).update(checkout_enabled=True)
        with self.assertRaises(PlanUnavailableError):
            select_plan(self.studio, "pro")
        select_plan(self.studio, "pro", enforce_customer_selectable=False)
        select_plan(self.studio, "pro", enforce_customer_selectable=False)
        SubscriptionLifecycleEvent.objects.filter(subscription=self.sub).update(created_at=self.yesterday.start)
        Subscription.objects.filter(pk=self.sub.pk).update(provider="none", provider_subscription_id="private-orphan",
            status="past_due")
        data = values(subscription_intelligence(self.finance, self.yesterday))
        self.assertEqual(data["subscription.provisioned", ""], 1)
        self.assertEqual(data["subscription.plan_changes", ""], 1)
        self.assertEqual(data["subscription.active_exits", ""], 0)
        self.assertEqual(data["subscription.provider_none_with_refs", ""], 1)
        self.assertEqual(data["subscription.lifecycle_drift", ""], 1)
        self.assertGreater(data["subscription.checkout_flags", ""], 0)
        for key in ("mrr", "arr", "collections", "paid_churn", "paid_retention", "provider_health"):
            self.assertIsNone(data["subscription."+key, ""])
        with self.assertRaises(PermissionDenied):
            subscription_intelligence(self.support, self.yesterday)

    def test_invalid_lifecycle_event_withholds_event_counts(self):
        SubscriptionLifecycleEvent.objects.create(subscription=self.sub, source="managed",
            previous_state={}, current_state={"plan": "free"})
        SubscriptionLifecycleEvent.objects.filter(subscription=self.sub).update(created_at=self.yesterday.start)
        data = values(subscription_intelligence(self.finance, self.yesterday))
        self.assertEqual(data["subscription.invalid_events", ""], 1)
        self.assertIsNone(data["subscription.plan_changes", ""])
        self.assertIsNone(data["subscription.provisioned", ""])
        self.assertEqual(data["subscription.lifecycle_drift", ""], 1)

    def test_version_isolation_and_missing_days(self):
        key = "finance.outstanding"
        self.assertEqual(REGISTRY[key].version, 2)
        old = MetricDefinition.objects.create(key=key, version=1, **REGISTRY[key].metadata())
        self.put(key, self.day, 9999, "USD", definition=old)
        self.assertIsNone(read_snapshot(self.admin, key, self.day)[0]["value"])
        self.put(key, self.day, 80, "USD")
        self.put(key, self.day, 900, "EUR")
        self.put("finance.gross_payments", self.yesterday, 15, "USD")
        result = history_report(self.admin, "photographer", "7", "USD")
        self.assertEqual(next(r for r in result["current"] if r["key"] == key)["value"], 80)
        total = next(r for r in result["summaries"] if r["key"] == "finance.gross_payments")
        self.assertEqual(total["coverage"], 1)
        self.assertIsNone(total["value"])
        self.assertEqual(history_report(self.admin, "photographer", "7", "EUR")["currency"], "EUR")

    def test_net_cash_requires_matching_run_and_can_be_negative(self):
        run = self.run_record(self.yesterday)
        self.put("finance.gross_payments", self.yesterday, 10, "USD", run=run)
        self.put("finance.refund_volume", self.yesterday, 40, "USD", run=run)
        self.put("finance.gross_payments", self.yesterday, 100, "EUR")
        self.put("finance.refund_volume", self.yesterday, 20, "EUR")
        report = history_report(self.admin, "photographer", "7", "USD")
        net = report["headers"].index("Net recorded cash")
        self.assertEqual(report["daily"][0]["cells"][net]["value"], -30)
        report = history_report(self.admin, "photographer", "7", "EUR")
        self.assertIsNone(report["daily"][0]["cells"][net]["value"])
        self.assertIsNone(next(r for r in report["summaries"] if r["key"] == "net_cash")["value"])

    def test_history_permissions_and_no_source_capture(self):
        self.put("finance.outstanding", self.day, 87654, "USD")
        self.put("finance_reconciliation.failed_checks", self.day, 2)
        self.put("subscription.active", self.day, 4)
        photo = reverse("internal_ops:photographer_intelligence")
        platform = reverse("internal_ops:subscription_intelligence")
        self.client.force_login(self.finance)
        with patch("apps.internal_ops.intelligence_snapshots._capture", side_effect=AssertionError("GET must not capture")):
            response = self.client.get(photo)
            self.assertContains(response, "Historical photographer monetary metrics retain")
            self.assertNotContains(response, "87,654")
            self.assertFalse(response.context["report"]["money_access"])
            self.assertContains(self.client.get(platform), "Subscription Intelligence")
        self.assertEqual(self.client.post(platform).status_code, 405)
        self.client.force_login(self.support)
        self.assertEqual(self.client.get(photo).status_code, 403)
        self.assertEqual(self.client.get(platform).status_code, 403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(photo), "USD 87,654.00")

    def test_snapshot_publication_contains_new_contracts_and_retains_versions(self):
        self.invoice()
        capture(self.admin, self.yesterday)
        self.assertEqual(read_snapshot(self.admin, "finance.outstanding", self.day)[0]["value"], 100)
        self.assertIsNone(read_snapshot(self.finance, "subscription.mrr", self.day)[0]["value"])
        self.assertEqual(read_snapshot(self.finance, "subscription.lifecycle_drift", self.day)[0]["value"], 0)
        self.assertEqual(read_snapshot(self.finance, "finance_reconciliation.failed_checks", self.day)[0]["value"], 0)
        self.assertEqual(read_snapshot(self.admin, "finance.applied_credits", self.yesterday)[0]["value"], 0)
        self.assertIsNone(read_snapshot(self.admin, "finance.outstanding", self.yesterday)[0]["value"])

    def test_currency_stock_identity_rejects_inconsistent_amounts(self):
        keys = ("finance.outstanding", "finance.overdue_value", "finance.upcoming_value", "finance.undated_value")
        readings = [Reading(k, None, status="unavailable") for k in REGISTRY if k not in keys]
        readings += [Reading(k, value, "USD") for k, value in zip(keys, (100, 50, 40, 20))]
        data = values(reconcile_readings(readings))
        for key in keys:
            self.assertIsNone(data[key, ""])

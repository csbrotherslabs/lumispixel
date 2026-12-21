"""Focused IW5.2–IW5.5 contracts, persistence and reconciliation."""
from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, SimpleTestCase
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.billing.models import Subscription
from apps.clients.models import Client, ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit
from .intelligence_contracts import Period, Reading, REGISTRY, authorize, growth_percent
from .intelligence_customers import customer_readings, subscription_readings
from .intelligence_finance import financial_readings
from .intelligence_snapshots import capture, read_snapshot, sync_registry, _current_day
from .models import Department, InternalRole, EmployeeProfile, MetricDefinition, MetricSnapshot, MetricAggregationRun


def values(readings):
    return {(v.key, v.dimension): v.value for v in readings}


class MetricContractTests(SimpleTestCase):
    def test_period_normalizes_and_previous_is_equal_length(self):
        offset = utc(timedelta(hours=-6))
        p = Period(datetime(2026, 1, 1, tzinfo=offset), datetime(2026, 1, 2, tzinfo=offset))
        self.assertEqual(p.start.hour, 6)
        self.assertEqual(p.previous().end, p.start)
        self.assertEqual(p.previous().end - p.previous().start, p.end - p.start)

    def test_period_rejects_naive_and_reversed(self):
        with self.assertRaises(ValidationError):
            Period(datetime(2026, 1, 1), datetime(2026, 1, 2))
        now = timezone.now()
        with self.assertRaises(ValidationError):
            Period(now, now)
        with self.assertRaises(ValidationError):
            Period(now - timedelta(days=367), now)

    def test_reading_zero_is_not_missing(self):
        self.assertEqual(Reading("customer.registered", 0).status, "measured")
        self.assertIsNone(Reading("customer.registered", None, status="unavailable").value)
        for invalid in (None, -1, 1.5, True, Decimal("NaN"), Decimal("1.1")):
            with self.assertRaises(ValidationError):
                Reading("customer.registered", invalid)
        with self.assertRaises(ValidationError):
            Reading("customer.registered", 0, status="unavailable")

    def test_growth_does_not_invent_zero_denominator(self):
        self.assertIsNone(growth_percent(5, 0))
        self.assertIsNone(growth_percent(None, 5))
        self.assertEqual(growth_percent(90, 100), Decimal("-10"))


class IntelligenceServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw5-admin@example.com", password="test")
        cls.outsider = User.objects.create_user(email="iw5-plain@example.com", password="test")
        cls.customer = User.objects.create_user(email="iw5-customer@example.com", password="test",
            account_status=User.AccountStatus.ACTIVE)
        ClientProfile.objects.create(user=cls.customer)
        cls.studio = PhotographerProfile.objects.create(user=cls.customer, slug="iw5-studio",
            business_type=PhotographerProfile.BusinessType.STUDIO)
        cls.other = User.objects.create_user(email="iw5-other@example.com", password="test",
            account_status=User.AccountStatus.SUSPENDED)
        ClientProfile.objects.create(user=cls.other)
        cls.support = User.objects.create_user(email="iw5-support@example.com", password="test",
            account_status=User.AccountStatus.ACTIVE)
        department, _ = Department.objects.get_or_create(code="customer-support", defaults={"name": "Customer Support"})
        role = InternalRole.objects.create(name="IW5 test support", code="iw5-test-support", department=department)
        cls.employee = EmployeeProfile.objects.create(user=cls.support, employee_id="IW5-SUPPORT",
            department=department, role=role, status=EmployeeProfile.Status.ACTIVE)
        cls.crm = Client.objects.create(photographer=cls.studio, first_name="CRM only")

    def setUp(self):
        now = timezone.now()
        self.period = Period(now - timedelta(days=1), now)

    def invoice(self, currency="USD", paid="0", due=None, status="sent"):
        return ClientInvoice.objects.create(photographer=self.studio, client=self.crm,
            currency=currency, total=Decimal("100"), amount_paid=Decimal(paid),
            status=status, due_date=due)

    def payment(self, invoice, amount, status="completed", paid_at=None):
        return InvoicePayment.objects.create(photographer=self.studio, invoice=invoice,
            amount=Decimal(amount), status=status, paid_at=paid_at or self.period.start)

    def test_customer_counts_overlap_and_enabled(self):
        data = values(customer_readings(self.support, self.period))
        self.assertEqual(data["customer.registered", ""], 2)
        self.assertEqual(data["customer.photographers", ""], 1)
        self.assertEqual(data["customer.clients", ""], 2)
        self.assertEqual(data["customer.overlap", ""], 1)
        self.assertEqual(data["customer.enabled", ""], 1)
        self.assertEqual(data["customer.studio_classified", ""], 1)
        self.assertEqual(data["customer.registrations", ""], 2)

    def test_registration_half_open_boundary(self):
        User.objects.filter(pk=self.other.pk).update(date_joined=self.period.end)
        User.objects.filter(pk=self.customer.pk).update(date_joined=self.period.start)
        self.assertEqual(values(customer_readings(self.admin, self.period))["customer.registrations", ""], 1)

    def test_subscription_distribution_is_current_and_read_only(self):
        sub = Subscription.objects.get(photographer=self.studio)
        before = Subscription.objects.count()
        data = values(subscription_readings(self.admin))
        self.assertEqual(data["subscription.total", ""], 1)
        self.assertEqual(data["subscription.active_by_plan", "plan:" + str(sub.plan_id)], 1)
        Subscription.objects.filter(pk=sub.pk).update(status=Subscription.Status.PAST_DUE)
        data = values(subscription_readings(self.admin))
        self.assertEqual(data["subscription.active", ""], 0)
        self.assertEqual(data["subscription.active_by_plan", ""], 0)
        self.assertEqual(data["subscription.past_due", ""], 1)
        self.assertEqual(Subscription.objects.count(), before)

    def test_authorization_and_revocation(self):
        for user in (self.outsider, self.support):
            with self.assertRaises(PermissionDenied):
                financial_readings(user, self.period)
        with self.assertRaises(PermissionDenied):
            subscription_readings(self.support)
        with self.assertRaises(PermissionDenied):
            authorize(self.admin, "unknown.metric")
        customer_readings(self.support, self.period)
        EmployeeProfile.objects.filter(pk=self.employee.pk).update(status=EmployeeProfile.Status.SUSPENDED)
        with self.assertRaises(PermissionDenied):
            customer_readings(self.support, self.period)

    def test_gross_payments_refunds_and_balances_are_currency_separated(self):
        today = timezone.now().date()
        usd = self.invoice("USD", "30", today - timedelta(days=1), "partially_paid")
        eur = self.invoice("EUR", "100", today, "paid")
        payment = self.payment(usd, "50")
        self.payment(eur, "100")
        self.payment(usd, "5", "failed")
        self.payment(usd, "5", "pending")
        PaymentRefund.objects.create(photographer=self.studio, payment=payment,
            amount=Decimal("20"), refunded_at=self.period.start)
        data = values(financial_readings(self.admin, self.period))
        self.assertEqual(data["finance.completed_payments", ""], 2)
        self.assertEqual(data["finance.gross_payments", "USD"], Decimal("50"))
        self.assertEqual(data["finance.gross_payments", "EUR"], Decimal("100"))
        self.assertEqual(data["finance.refund_volume", "USD"], Decimal("20"))
        self.assertEqual(data["finance.outstanding", "USD"], Decimal("70"))
        self.assertEqual(data["finance.outstanding", "EUR"], Decimal("0"))
        self.assertEqual(data["finance.overdue_value", "EUR"], Decimal("0"))
        self.assertEqual(data["finance.overdue", ""], 1)
        self.assertIsNone(data["finance.platform_revenue", ""])

    def test_payment_boundary_and_missing_due_date(self):
        invoice = self.invoice(paid="10", status="partially_paid")
        self.payment(invoice, "10", paid_at=self.period.end)
        data = values(financial_readings(self.admin, self.period))
        self.assertEqual(data["finance.completed_payments", ""], 0)
        self.assertEqual(data["finance.undated", ""], 1)
        self.assertEqual(data["finance.outstanding", "USD"], Decimal("90"))

    def test_unreconciled_legacy_balance_fails_closed(self):
        self.invoice(paid="10", status="partially_paid")
        data = values(financial_readings(self.admin, self.period))
        self.assertIsNone(data["finance.outstanding", ""])
        self.assertIsNone(data["finance.overdue", ""])

    def test_credit_application_ambiguity_fails_closed(self):
        invoice = self.invoice()
        InvoiceCredit.objects.create(photographer=self.studio, invoice=invoice,
            amount=Decimal("10"), original_amount=Decimal("10"), remaining_amount=Decimal("5"),
            status=InvoiceCredit.Status.DRAFT)
        data = values(financial_readings(self.admin, self.period))
        self.assertIsNone(data["finance.applied_credits", ""])
        self.assertIsNone(data["finance.outstanding", ""])

    def test_refund_cannot_exceed_original_payment(self):
        invoice = self.invoice(paid="10", status="partially_paid")
        payment = self.payment(invoice, "10")
        PaymentRefund.objects.create(photographer=self.studio, payment=payment,
            amount=Decimal("11"), refunded_at=self.period.start)
        data = values(financial_readings(self.admin, self.period))
        self.assertIsNone(data["finance.refund_volume", ""])
        self.assertIsNone(data["finance.outstanding", ""])

    def test_cross_workspace_financial_relationship_fails_closed(self):
        second = PhotographerProfile.objects.create(user=self.other, slug="iw5-second")
        invoice = self.invoice()
        InvoicePayment.objects.create(photographer=second, invoice=invoice, amount=Decimal("10"))
        data = values(financial_readings(self.admin, self.period))
        self.assertTrue(all(v is None for v in data.values()))

    def test_registry_sync_is_idempotent_and_version_drift_rejected(self):
        sync_registry()
        sync_registry()
        self.assertEqual(MetricDefinition.objects.count(), len(REGISTRY))
        MetricDefinition.objects.filter(key="customer.registered").update(label="Drift")
        with self.assertRaises(ValidationError):
            sync_registry()

    def test_capture_is_idempotent_and_no_historic_stock_backfill(self):
        first = capture(self.admin, self.period)
        self.assertEqual(first.status, MetricAggregationRun.Status.PARTIAL)
        n = MetricSnapshot.objects.count()
        capture(self.admin, self.period)
        self.assertEqual(MetricSnapshot.objects.count(), n)
        day = _current_day(timezone.now())
        self.assertEqual(read_snapshot(self.support, "customer.registered", day)[0]["value"], 2)
        historic = Period(day.start - timedelta(days=2), day.start - timedelta(days=1))
        self.assertEqual(read_snapshot(self.support, "customer.registered", historic)[0]["status"], "unavailable")
        with self.assertRaises(PermissionDenied):
            read_snapshot(self.support, "finance.outstanding", day)
        with self.assertRaises(PermissionDenied):
            capture(self.support, self.period)

    def test_snapshot_retains_last_good_value_after_unavailable_refresh(self):
        invoice = self.invoice()
        capture(self.admin, self.period)
        day = _current_day(timezone.now())
        ClientInvoice.objects.filter(pk=invoice.pk).update(amount_paid=Decimal("10"))
        capture(self.admin, self.period)
        old = read_snapshot(self.admin, "finance.outstanding", day)[0]
        self.assertEqual(old["value"], Decimal("100"))
        self.assertEqual(old["status"], "stale")

    def test_capture_exception_rolls_back_and_marks_failure(self):
        capture(self.admin, self.period)
        n = MetricSnapshot.objects.count()
        with patch("apps.internal_ops.intelligence_snapshots._financial_readings", side_effect=RuntimeError("synthetic")):
            with self.assertRaises(RuntimeError):
                capture(self.admin, self.period)
        self.assertEqual(MetricSnapshot.objects.count(), n)
        self.assertTrue(MetricAggregationRun.objects.filter(status="failed").exists())

    def test_snapshot_database_constraints(self):
        capture(self.admin, self.period)
        row = MetricSnapshot.objects.filter(status="measured").first()
        with self.assertRaises(IntegrityError), transaction.atomic():
            MetricSnapshot.objects.filter(pk=row.pk).update(value=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MetricSnapshot.objects.create(definition=row.definition, run=row.run, dimension=row.dimension,
                period_start=row.period_start, period_end=row.period_end, calculated_at=row.calculated_at,
                status=row.status, value=row.value)

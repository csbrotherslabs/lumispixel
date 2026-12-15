"""Focused Batch B acceptance: actual recorded cash, credit evidence and exceptions."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.clients.models import Client, ClientInvoice, CreditApplication, InvoiceCredit, InvoicePayment, PaymentRefund
from apps.dashboard.financial import financial_summary
from apps.dashboard.financial_analytics import financial_analytics
from apps.dashboard.financial_actions import add_credit, issue_refund, record_payment, use_credit
from apps.dashboard.financial_transactions import transaction_records
from .financial_operations import financial_report
from .financial_contracts import platform_money
from .models import Department, EmployeeProfile, InternalRole


class FinancialIntegrityTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(email="iw9b-admin@example.invalid", password="test-password")
        self.owner = User.objects.create_user(email="iw9b-owner@example.invalid", password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        self.profile = PhotographerProfile.objects.create(user=self.owner, slug="iw9b-studio", onboarding_completed=True)
        self.customer = Client.objects.create(photographer=self.profile, first_name="Private client")
        self.today = timezone.localdate()
        self.invoice = self.make_invoice("USD", self.today-timedelta(days=1))
        self.url = reverse("internal_ops:photographer_financial_operations")

    def make_invoice(self, currency, due):
        return ClientInvoice.objects.create(photographer=self.profile, client=self.customer,
            currency=currency, total=Decimal("100"), status="sent", due_date=due)

    def pay(self, invoice, amount, key):
        return record_payment(self.profile, {"invoice": invoice.pk, "client": self.customer.pk,
            "amount": amount, "method": "cash", "submission_key": key}, send_receipt=False)[0]

    def credit(self, invoice=None, amount="50", **extra):
        return add_credit(self.profile, {"invoice": (invoice or self.invoice).pk, "client": self.customer.pk,
            "amount": amount, "reason": "Service recovery", **extra})[0]

    def test_current_outstanding_and_recorded_cash_by_currency(self):
        eur = self.make_invoice("EUR", None)
        self.pay(self.invoice, "40", "usd")
        self.pay(eur, "60", "eur")
        issue_refund(self.profile, {"payment": InvoicePayment.objects.get(invoice=self.invoice).pk,
            "amount": "10", "reason": "Adjustment", "submission_key": "refund"})
        credit = self.credit()
        use_credit(self.profile, credit.pk, "20", submission_key="apply")
        # Outstanding includes an older invoice, independent of flow period.
        ClientInvoice.objects.filter(pk=self.invoice.pk).update(created_at=timezone.now()-timedelta(days=120))
        usd = financial_summary(self.profile, "this_month", "USD")["values"]
        self.assertEqual(usd["collected"], Decimal("40"))
        self.assertEqual(usd["refunds"], Decimal("10"))
        self.assertEqual(usd["credits"], Decimal("20"))
        self.assertEqual(usd["outstanding"], Decimal("50"))
        self.assertEqual(financial_summary(self.profile, "this_month", "EUR")["values"]["collected"], Decimal("60"))
        self.assertEqual(financial_analytics(self.profile, "this_month", "EUR")["current_total"], "€60.00")
        report = financial_report(self.admin)
        self.assertTrue(report["valid"], report["exceptions"])
        rows = {r["currency"]: r for r in report["currencies"]}
        self.assertEqual(rows["USD"]["net_cash"], Decimal("30"))
        self.assertEqual(rows["USD"]["applied"], Decimal("20"))
        self.assertEqual(rows["USD"]["overdue"], Decimal("50"))
        self.assertEqual(rows["EUR"]["undated"], Decimal("40"))
        self.assertEqual(report["overdue_count"], 1)
        self.assertTrue(all(row["value"] is None for row in platform_money(self.admin)))
        records = transaction_records(self.profile, {"range": "all_time"}, "all", currency="USD")["rows"]
        self.assertTrue(any(row["currency"] == "EUR" and "€" in row["gross"] for row in records))

    def test_credit_partial_replay_final_and_payment_cap(self):
        credit = self.credit(amount="80")
        use_credit(self.profile, credit.pk, "30", submission_key="once")
        use_credit(self.profile, credit.pk, "30", submission_key="once")
        self.assertEqual(credit.applications.count(), 1)
        with self.assertRaises(ValidationError):
            use_credit(self.profile, credit.pk, "31", submission_key="once")
        with self.assertRaises(ValidationError):
            self.pay(self.invoice, "71", "overpay")
        use_credit(self.profile, credit.pk, "50", submission_key="second")
        self.pay(self.invoice, "20", "finish")
        self.invoice.refresh_from_db()
        credit.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("20"))
        self.assertEqual(self.invoice.balance, Decimal("0"))
        self.assertEqual(self.invoice.status, "paid")
        self.assertEqual(credit.remaining_amount, Decimal("0"))
        self.assertEqual(credit.applications.count(), 2)

    def test_expired_void_and_legacy_credit_fail_closed(self):
        expired = self.credit(expires_at=self.today-timedelta(days=1))
        with self.assertRaises(ValidationError):
            use_credit(self.profile, expired.pk, "1")
        InvoiceCredit.objects.filter(pk=expired.pk).update(status="void")
        with self.assertRaises(ValidationError):
            use_credit(self.profile, expired.pk, "1")
        legacy = InvoiceCredit.objects.create(photographer=self.profile, invoice=self.invoice,
            amount=20, original_amount=20, remaining_amount=10, status="draft")
        report = financial_report(self.admin)
        self.assertFalse(report["valid"])
        self.assertEqual(report["currencies"], [])
        self.assertIn("Credit application evidence mismatch", [r["label"] for r in report["exceptions"]])
        with self.assertRaises(ValidationError):
            self.pay(self.invoice, "10", "blocked")
        self.assertFalse(legacy.applications.exists())

    def test_application_evidence_failure_rolls_back(self):
        credit = self.credit()
        with patch("apps.dashboard.financial_actions.CreditApplication.objects.create", side_effect=RuntimeError("write failed")):
            with self.assertRaises(RuntimeError):
                use_credit(self.profile, credit.pk, "20", submission_key="rollback")
        self.invoice.refresh_from_db()
        credit.refresh_from_db()
        self.assertEqual(credit.remaining_amount, Decimal("50"))
        self.assertEqual(self.invoice.balance, Decimal("100"))
        self.assertEqual(self.invoice.status, "sent")
        self.assertFalse(CreditApplication.objects.exists())

    def test_refund_and_cash_integrity_exceptions(self):
        payment = self.pay(self.invoice, "50", "paid")
        PaymentRefund.objects.create(photographer=self.profile, payment=payment, amount=Decimal("51"))
        report = financial_report(self.admin)
        self.assertFalse(report["valid"])
        self.assertIn("Payment over-refunded", [r["label"] for r in report["exceptions"]])
        self.assertIsNone(report["overdue_count"])
        with self.assertRaises(ValidationError):
            self.pay(self.invoice, "1", "blocked")
        self.assertEqual(self.invoice.payments.count(), 1)

    def test_internal_aggregate_permission_and_samples(self):
        User = get_user_model()
        finance, _ = Department.objects.get_or_create(code="finance", defaults={"name": "Finance"})
        role = InternalRole.objects.create(code="iw9b-finance", name="IW9B Finance", department=finance)
        user = User.objects.create_user(email="iw9b-finance@example.invalid", password="test-password", account_status="active", email_verified=True)
        EmployeeProfile.objects.create(user=user, employee_id="IW9B-FIN", department=finance, role=role, status="active")
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        with self.assertRaises(PermissionDenied):
            financial_report(self.owner)
        ClientInvoice.objects.filter(pk=self.invoice.pk).update(amount_paid=10)
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertContains(response, "Financial amounts unavailable")
        self.assertNotContains(response, "Private client")
        self.assertNotContains(response, "Sample record IDs")
        self.assertTrue(all(not r["sample"] for r in response.context["report"]["exceptions"]))
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url), "Sample record IDs")

    def test_credit_endpoint_confirmation_and_replay(self):
        credit = self.credit()
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:financial_action", args=["credit_apply"])
        data = {"credit": credit.pk, "amount": "10", "submission_key": "web"}
        self.assertEqual(self.client.post(url, data).status_code, 400)
        data["confirmed"] = "yes"
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(credit.applications.count(), 1)
        self.assertContains(self.client.get(reverse("photographer_workspace:financial_record_detail", args=["credit", credit.pk])), "Credit applications")

    def test_cross_workspace_credit_is_not_applicable(self):
        credit = self.credit()
        User = get_user_model()
        outsider = User.objects.create_user(email="iw9b-outsider@example.invalid", password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        studio = PhotographerProfile.objects.create(user=outsider, slug="iw9b-outsider", onboarding_completed=True)
        with self.assertRaises(ValidationError):
            use_credit(studio, credit.pk, "10", submission_key="foreign")
        self.assertFalse(credit.applications.exists())

    def test_credit_settlement_suppresses_booking_balance_reminder(self):
        from apps.clients.models import ClientSession
        from apps.dashboard.financial_automation import outstanding_booking
        booking = ClientSession.objects.create(photographer=self.profile, client=self.customer,
            session_type="Portrait", starts_at=timezone.now()+timedelta(days=1), status="confirmed",
            pricing_confirmed=True, booking_value=100, payment_currency="USD")
        self.invoice.booking = booking
        self.invoice.save(update_fields=["booking"])
        credit = self.credit(amount="100")
        use_credit(self.profile, credit.pk, "100", submission_key="cover")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("0"))
        self.assertEqual(self.invoice.status, "paid")
        self.assertEqual(outstanding_booking(booking), Decimal("0"))

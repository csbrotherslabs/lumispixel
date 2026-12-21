from datetime import timedelta
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from apps.accounts.models import User, PhotographerProfile
from apps.clients.models import Client, ClientInvoice, ClientSession
from apps.dashboard.financial_actions import record_payment
from apps.dashboard.financial_automation import queue_booking_reminder, financial_metrics
from apps.notifications.models import EmailDelivery
from apps.notifications.lifecycle import eligible


class FinancialAutomationTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(email="finance-owner@example.com", password="test",
            email_verified=True, account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.PHOTOGRAPHER)
        self.profile = PhotographerProfile.objects.create(user=user, slug="finance-auto", onboarding_completed=True)
        self.customer = Client.objects.create(photographer=self.profile, first_name="Client", email="finance-client@example.com")
        self.booking = ClientSession.objects.create(photographer=self.profile, client=self.customer,
            session_type="Portrait", starts_at=timezone.now()+timedelta(days=1), status="confirmed",
            pricing_confirmed=True, booking_value=100, payment_currency="USD")
        self.invoice = ClientInvoice.objects.create(photographer=self.profile, client=self.customer,
            booking=self.booking, invoice_number="INV-AUTO", total=100, status="sent")

    def test_receipt_is_queued_once_and_metrics_distinguish_sent(self):
        data = {"client": self.customer.pk, "invoice": self.invoice.pk, "amount": "50",
                "method": "cash", "submission_key": "receipt-replay"}
        record_payment(self.profile, data)
        record_payment(self.profile, data)
        delivery = EmailDelivery.objects.get(lifecycle_kind="payment.receipt")
        self.assertTrue(eligible(delivery))
        self.assertEqual(financial_metrics()["receipts_sent"], 0)
        self.assertEqual(financial_metrics()["payments_processed"], 1)

    def test_reminder_deduplication_and_paid_suppression(self):
        day = timezone.localdate()
        self.assertTrue(queue_booking_reminder(self.booking.pk, day))
        self.assertFalse(queue_booking_reminder(self.booking.pk, day))
        delivery = EmailDelivery.objects.get(lifecycle_kind="booking.balance")
        self.assertTrue(eligible(delivery))
        record_payment(self.profile, {"client": self.customer.pk, "invoice": self.invoice.pk,
            "amount": "100", "method": "cash", "submission_key": "full-payment"})
        self.assertFalse(eligible(delivery))

    def test_post_event_and_cancelled_booking(self):
        self.booking.starts_at = timezone.now()-timedelta(days=1)
        self.booking.status = "completed"
        self.booking.save()
        self.assertTrue(queue_booking_reminder(self.booking.pk, timezone.localdate()))
        delivery = EmailDelivery.objects.get(lifecycle_kind="booking.balance")
        self.booking.status = "cancelled"
        self.booking.save()
        self.assertFalse(eligible(delivery))


    def test_receipt_queue_exception_rolls_back_payment(self):
        from unittest.mock import patch
        from apps.clients.models import InvoicePayment, InvoiceActivity
        with patch("apps.dashboard.financial_automation.queue_transactional_email", side_effect=RuntimeError("queue unavailable")):
            with self.assertRaises(RuntimeError):
                record_payment(self.profile, {"client": self.customer.pk, "invoice": self.invoice.pk,
                    "amount": "50", "method": "cash", "submission_key": "rollback"})
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("0"))
        self.assertEqual(self.invoice.status, "sent")
        self.assertFalse(InvoicePayment.objects.filter(invoice=self.invoice).exists())
        self.assertFalse(InvoiceActivity.objects.filter(invoice=self.invoice, action="payment_received").exists())
        self.assertFalse(EmailDelivery.objects.filter(lifecycle_kind="payment.receipt").exists())

    def test_credit_conflicting_replay_rejected(self):
        from django.core.exceptions import ValidationError
        from apps.dashboard.financial_actions import add_credit
        data = {"client": self.customer.pk, "invoice": self.invoice.pk, "amount": "20",
                "reason": "Test credit", "submission_key": "credit-replay"}
        credit, replay = add_credit(self.profile, data)
        self.assertFalse(replay)
        self.assertEqual(add_credit(self.profile, data), (credit, True))
        with self.assertRaises(ValidationError):
            add_credit(self.profile, {**data, "amount": "30"})


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection, close_old_connections, connections
from django.test import TransactionTestCase
from django.core.exceptions import ValidationError
from unittest import skipUnless


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class FinancialConcurrencyTests(TransactionTestCase):
    def setUp(self):
        from apps.billing.models import Plan
        # TransactionTestCase flushes migration-seeded plans between tests.
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        FinancialAutomationTests.setUp(self)

    def race(self, operation, requests):
        barrier = Barrier(len(requests))
        profile_id = self.profile.pk
        def execute(data):
            close_old_connections()
            try:
                profile = PhotographerProfile.objects.get(pk=profile_id)
                barrier.wait(timeout=15)
                try:
                    result, replay = operation(profile, data)
                    return ("replay" if replay else "created", result.pk)
                except ValidationError:
                    return ("rejected", None)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            return list(pool.map(execute, requests))

    def test_concurrent_payments_cannot_overpay(self):
        from apps.clients.models import InvoicePayment
        data = {"client": self.customer.pk, "invoice": self.invoice.pk,
                "amount": "75", "method": "cash"}
        results = self.race(record_payment, [{**data, "submission_key": key} for key in ("p1", "p2")])
        self.assertCountEqual([r[0] for r in results], ["created", "rejected"])
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("75"))
        self.assertEqual(InvoicePayment.objects.filter(invoice=self.invoice).count(), 1)
        self.assertEqual(EmailDelivery.objects.filter(lifecycle_kind="payment.receipt").count(), 1)

    def test_concurrent_same_key_creates_one_payment(self):
        data = {"client": self.customer.pk, "invoice": self.invoice.pk,
                "amount": "50", "method": "cash", "submission_key": "same-key"}
        results = self.race(record_payment, [data, data])
        self.assertCountEqual([r[0] for r in results], ["created", "replay"])
        self.assertEqual(results[0][1], results[1][1])
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("50"))
        self.assertEqual(EmailDelivery.objects.filter(lifecycle_kind="payment.receipt").count(), 1)

    def test_concurrent_refunds_cannot_exceed_payment(self):
        from apps.dashboard.financial_actions import issue_refund
        from apps.clients.models import PaymentRefund
        payment, _ = record_payment(self.profile, {"client": self.customer.pk, "invoice": self.invoice.pk,
            "amount": "100", "method": "cash", "submission_key": "refund-payment"})
        data = {"payment": payment.pk, "amount": "75", "reason": "Test refund"}
        results = self.race(issue_refund, [{**data, "submission_key": key} for key in ("r1", "r2")])
        self.assertCountEqual([r[0] for r in results], ["created", "rejected"])
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("25"))
        self.assertEqual(self.invoice.status, "partially_paid")
        self.assertEqual(PaymentRefund.objects.filter(payment=payment).count(), 1)

    def test_concurrent_credit_and_payment_cannot_over_settle(self):
        from apps.dashboard.financial_actions import add_credit, use_credit
        from apps.clients.models import CreditApplication
        credit, _ = add_credit(self.profile, {"client": self.customer.pk, "invoice": self.invoice.pk,
            "amount": "75", "reason": "Test credit", "submission_key": "issue-race"})
        def operation(profile, data):
            if data["kind"] == "credit":
                return use_credit(profile, credit.pk, "75", submission_key="apply-race"), False
            return record_payment(profile, {"client": self.customer.pk, "invoice": self.invoice.pk,
                "amount": "75", "method": "cash", "submission_key": "payment-race"}, send_receipt=False)
        results = self.race(operation, [{"kind": "credit"}, {"kind": "payment"}])
        self.assertCountEqual([r[0] for r in results], ["created", "rejected"])
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.balance, Decimal("25"))
        self.assertEqual(self.invoice.amount_paid + sum((event.amount for event in CreditApplication.objects.filter(credit=credit)), Decimal("0")), Decimal("75"))

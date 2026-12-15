"""Reference parity for the set-based PostgreSQL evidence projection."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Subscription, SubscriptionLifecycleEvent
from apps.clients.models import (Client, ClientSession, ClientInvoice, InvoicePayment,
    PaymentRefund, InvoiceCredit, CreditApplication)
from .financial_operations import financial_scope, reconciliation_projection, financial_report
from .financial_reconciliation_sql import CHECK_LABELS, _execute_projection
from .intelligence_subscriptions import _subscription_stock


class ReconciliationProjectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="iw9131-admin@example.invalid", password="test")
        for n in (1, 2):
            user = User.objects.create_user(email=f"iw9131-{n}@example.invalid", password="test",
                primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
            profile = PhotographerProfile.objects.create(user=user, slug=f"iw9131-{n}", onboarding_completed=True)
            client = Client.objects.create(photographer=profile, first_name=f"Client {n}")
            setattr(cls, f"profile{n}", profile)
            setattr(cls, f"client{n}", client)

    def invoice(self, **kwargs):
        fields = dict(photographer=self.profile1, client=self.client1, total=Decimal("100"),
            currency="USD", status="sent")
        fields.update(kwargs)
        return ClientInvoice.objects.create(**fields)

    def payment(self, invoice, **kwargs):
        fields = dict(photographer=self.profile1, invoice=invoice, amount=Decimal("20"), status="completed")
        fields.update(kwargs)
        return InvoicePayment.objects.create(**fields)

    def refund(self, payment, **kwargs):
        fields = dict(photographer=self.profile1, payment=payment, amount=Decimal("5"), status="completed")
        fields.update(kwargs)
        return PaymentRefund.objects.create(**fields)

    def credit(self, invoice, **kwargs):
        fields = dict(photographer=self.profile1, invoice=invoice, amount=Decimal("20"),
            original_amount=Decimal("20"), remaining_amount=Decimal("10"), status="draft")
        fields.update(kwargs)
        return InvoiceCredit.objects.create(**fields)

    def projection(self, *, samples=True, reference=False):
        *_, balances, checks = financial_scope()
        return reconciliation_projection(checks, balances, timezone.localdate(),
            samples=samples, reference=reference)

    def test_multiple_ledger_children_do_not_multiply_balances(self):
        today = timezone.localdate()
        invoice = self.invoice(amount_paid=Decimal("40"), due_date=today-timedelta(days=1))
        p1 = self.payment(invoice, amount=Decimal("30"))
        p2 = self.payment(invoice, amount=Decimal("25"))
        self.refund(p1)
        self.refund(p1)
        self.refund(p2)
        self.refund(p2, amount=Decimal("100"), status="pending")
        self.payment(invoice, amount=Decimal("100"), status="pending")
        for _ in range(2):
            c = self.credit(invoice)
            for _ in range(2):
                CreditApplication.objects.create(credit=c, amount=Decimal("5"), currency="USD")
        self.invoice(currency="EUR", due_date=today)
        self.invoice(currency="USD")
        self.invoice(currency="USD", status="draft")
        self.invoice(currency="USD", status="void")
        actual = self.projection()
        self.assertEqual(actual, self.projection(reference=True))
        counts, exceptions, grouped = actual
        self.assertEqual(counts,[0]*15)
        self.assertEqual(exceptions,[])
        rows = {row["currency"]:row for row in grouped}
        self.assertEqual(rows["USD"]["issued"],2)
        self.assertEqual(rows["USD"]["outstanding"],Decimal("140"))
        self.assertEqual(rows["USD"]["overdue"],Decimal("40"))
        self.assertEqual(rows["USD"]["undated"],Decimal("100"))
        self.assertEqual(rows["EUR"]["upcoming"],Decimal("100"))
        self.assertEqual(rows["EUR"]["upcoming_count"],1)
        report = financial_report(self.admin)
        self.assertTrue(report["valid"])

    def test_all_fifteen_checks_and_bounded_samples_match_reference(self):
        foreign = self.invoice(client=self.client2)
        self.payment(foreign, photographer=self.profile2)
        p = self.payment(foreign)
        self.refund(p, photographer=self.profile2)
        self.credit(foreign, photographer=self.profile2)
        for _ in range(12):
            self.invoice(currency="XXX")
        booking = ClientSession.objects.create(photographer=self.profile1, client=self.client1,
            session_type="Portrait", starts_at=timezone.now(), payment_currency="EUR",
            pricing_confirmed=True, booking_value=100, balance_due_date=timezone.localdate())
        self.invoice(booking=booking)
        draft = self.invoice(status="draft")
        self.payment(draft, processor_fee=Decimal("21"))
        c = self.credit(draft)
        CreditApplication.objects.create(credit=c, amount=10, currency="EUR")
        p = self.payment(self.invoice(), status="pending")
        self.refund(p, amount=Decimal("25"))
        self.invoice(status="paid")
        over = self.invoice(amount_paid=Decimal("90"))
        self.payment(over, amount=Decimal("90"))
        c = self.credit(over, status="applied", remaining_amount=0)
        CreditApplication.objects.create(credit=c, amount=20, currency="USD")
        actual = self.projection()
        self.assertEqual(actual,self.projection(reference=True))
        counts, exceptions, grouped = actual
        self.assertEqual(len(counts),15)
        self.assertEqual({row["label"] for row in exceptions},set(CHECK_LABELS))
        self.assertTrue(all(n>0 for n in counts))
        self.assertEqual(grouped,[])
        currency = next(row for row in exceptions if row["label"]=="Invalid invoice currency")
        self.assertEqual(currency["count"],12)
        self.assertEqual(len(currency["sample"]),10)
        self.assertEqual(currency["sample"], sorted(currency["sample"]))
        # A record violating multiple predicates must still appear under each
        # independent category after clean-row filtering.
        by_label = {row["label"]: row for row in exceptions}
        self.assertEqual(
            set(by_label["Payment fee exceeds amount"]["sample"]) &
            set(by_label["Completed payment on non-issued invoice"]["sample"]),
            set(InvoicePayment.objects.filter(invoice=draft).values_list("pk", flat=True)),
        )
        private = self.projection(samples=False)
        self.assertEqual(private,self.projection(samples=False,reference=True))
        self.assertTrue(all(not row["sample"] for row in private[1]))
        self.assertFalse(financial_report(self.admin)["valid"])
        self.assertEqual(financial_report(self.admin)["currencies"],[])

    def test_join_predicates_preserve_parent_status_and_refund_owner_grain(self):
        # Only the same-owner completed refunds affect invoice cash evidence,
        # but all completed refunds count toward the per-payment refund cap.
        issued = self.invoice(amount_paid=Decimal("25"))
        paid = self.payment(issued, amount=Decimal("40"))
        self.refund(paid, amount=Decimal("15"))
        foreign_refund = self.refund(paid, amount=Decimal("30"), photographer=self.profile2)
        self.refund(paid, amount=Decimal("100"), status="pending")
        self.refund(paid, amount=Decimal("100"), status="failed")

        # Completed payments on both draft and void invoices are findings;
        # non-completed payment records alone are not.
        draft = self.invoice(status="draft")
        void = self.invoice(status="void")
        draft_paid = self.payment(draft)
        void_paid = self.payment(void)
        self.payment(draft, status="pending")
        self.payment(void, status="failed")

        # Completed refunds against non-completed parents count individually,
        # irrespective of the parent status or refund ownership.
        pending = self.payment(self.invoice(), status="pending")
        failed = self.payment(self.invoice(), status="failed")
        canceled = self.payment(self.invoice(), status="canceled")
        bad_refunds = [self.refund(pending), self.refund(pending), self.refund(failed),
                       self.refund(canceled)]
        self.refund(pending, status="pending")
        self.refund(failed, status="failed")
        self.refund(canceled, status="canceled")

        actual = self.projection()
        self.assertEqual(actual, self.projection(reference=True))
        _, exceptions, grouped = actual
        by_label = {row["label"]: row for row in exceptions}
        expected = {
            "Payment over-refunded": [paid.pk],
            "Refund ownership mismatch": [foreign_refund.pk],
            "Completed payment on non-issued invoice": sorted([draft_paid.pk, void_paid.pk]),
            "Refund without completed payment": sorted(row.pk for row in bad_refunds),
            # Refunds on non-completed payments also reduce the cash-evidence
            # total under the original ORM rule, so these invoices disagree.
            "Cash ledger differs from invoice": sorted([pending.invoice_id, failed.invoice_id, canceled.invoice_id]),
        }
        self.assertEqual(set(by_label), set(expected))
        for label, ids in expected.items():
            self.assertEqual(by_label[label]["count"], len(ids), label)
            self.assertEqual(by_label[label]["sample"], ids, label)
        self.assertEqual(grouped, [])
        self.assertEqual(self.projection(samples=False), self.projection(samples=False, reference=True))

    def test_empty_and_legacy_credit_projection(self):
        self.assertEqual(self.projection(),([0]*15,[],[]))
        i = self.invoice()
        self.credit(i, original_amount=0, remaining_amount=0, status="applied")
        self.assertEqual(self.projection(), self.projection(reference=True))
        self.assertEqual(self.projection()[1][0]["label"],"Credit application evidence mismatch")

        # Currency extrema must detect both low and high mismatches even when
        # the total applied amount exactly matches consumed credit.
        for currency in ("CAD", "ZZZ"):
            mixed = self.credit(self.invoice(currency="USD"))
            CreditApplication.objects.create(credit=mixed, amount=5, currency="USD")
            CreditApplication.objects.create(credit=mixed, amount=5, currency=currency)
        self.assertEqual(self.projection(), self.projection(reference=True))
        finding = next(row for row in self.projection()[1]
                       if row["label"] == "Credit application evidence mismatch")
        self.assertEqual(finding["count"], 3)
        self.assertEqual(len(finding["sample"]), 3)
        self.assertEqual(self.projection(samples=False), self.projection(samples=False, reference=True))

    def test_shared_live_flow_projection_matches_independent_orm(self):
        now = timezone.now()
        start = now - timedelta(days=30)
        usd = self.invoice(amount_paid=Decimal("40"))
        p1 = self.payment(usd, amount=Decimal("30"), paid_at=start)
        p2 = self.payment(usd, amount=Decimal("20"), paid_at=start-timedelta(seconds=1))
        self.refund(p1, amount=Decimal("5"), refunded_at=start)
        self.refund(p2, amount=Decimal("5"), refunded_at=now)
        self.refund(p1, status="pending", refunded_at=start)
        self.refund(p1, status="failed", refunded_at=start)
        self.payment(usd, status="pending", paid_at=start)
        self.payment(usd, status="failed", paid_at=start)
        eur = self.invoice(currency="EUR", amount_paid=Decimal("20"))
        self.payment(eur, paid_at=now-timedelta(seconds=1))
        credit = self.credit(eur)
        a1 = CreditApplication.objects.create(credit=credit, amount=5, currency="EUR")
        a2 = CreditApplication.objects.create(credit=credit, amount=5, currency="EUR")
        CreditApplication.objects.filter(pk=a1.pk).update(applied_at=start)
        CreditApplication.objects.filter(pk=a2.pk).update(applied_at=now)

        with patch("apps.internal_ops.financial_operations.timezone.now", return_value=now):
            actual = financial_report(self.admin)
            with patch("apps.internal_ops.financial_operations.reconciliation_projection",
                    side_effect=lambda *args, **kwargs: reconciliation_projection(*args, **kwargs, reference=True)):
                expected = financial_report(self.admin)
            self.assertEqual(actual, expected)
            self.assertTrue(actual["valid"], actual["exceptions"])
            rows = {row["currency"]: row for row in actual["currencies"]}
            self.assertEqual(rows["USD"]["received"], Decimal("30"))
            self.assertEqual(rows["USD"]["refunded"], Decimal("5"))
            self.assertEqual(rows["USD"]["payment_count"], 1)
            self.assertEqual(rows["USD"]["refund_count"], 1)
            self.assertEqual(rows["EUR"]["received"], Decimal("20"))
            self.assertEqual(rows["EUR"]["applied"], Decimal("5"))
            self.assertEqual(rows["EUR"]["application_count"], 1)
            for name in ("failed_payments", "pending_payments", "failed_refunds", "pending_refunds"):
                self.assertEqual(actual[name], 1, name)
            self.invoice(currency="XXX")
            actual = financial_report(self.admin)
            with patch("apps.internal_ops.financial_operations.reconciliation_projection",
                    side_effect=lambda *args, **kwargs: reconciliation_projection(*args, **kwargs, reference=True)):
                self.assertEqual(actual, financial_report(self.admin))
            self.assertFalse(actual["valid"])
            self.assertEqual(actual["currencies"], [])

    @override_settings(IW9_LEDGER_WORK_MEM_MB=16)
    def test_projection_memory_is_restored_on_success_and_failure(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL execution setting required")
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('work_mem', '4MB', true)")
            self.assertEqual(_execute_projection("SELECT current_setting('work_mem')", ()), [("16MB",)])
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_setting('work_mem')")
                self.assertEqual(cursor.fetchone()[0], "4MB")
            with self.assertRaises(DatabaseError):
                _execute_projection("SELECT 1 / 0", ())
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_setting('work_mem')")
                self.assertEqual(cursor.fetchone()[0], "4MB")
            transaction.set_rollback(True)

    def test_subscription_latest_event_and_duplicate_reference_parity(self):
        s1 = Subscription.objects.get(photographer=self.profile1)
        s2 = Subscription.objects.get(photographer=self.profile2)
        Subscription.objects.filter(pk__in=(s1.pk,s2.pk)).update(provider="stripe",
            provider_subscription_id="shared", provider_customer_id="")
        SubscriptionLifecycleEvent.objects.filter(subscription=s2).delete()
        now = timezone.now()
        state = {"plan":s1.plan.code,"status":s1.status,"interval":s1.billing_interval,
            "provider":"stripe","cancel_at_period_end":False}
        older = SubscriptionLifecycleEvent.objects.create(subscription=s1,source="managed",
            previous_state={},current_state={**state,"status":"past_due"})
        newer = SubscriptionLifecycleEvent.objects.create(subscription=s1,source="managed",
            previous_state={},current_state=state)
        SubscriptionLifecycleEvent.objects.filter(pk__in=(older.pk,newer.pk)).update(created_at=now)
        actual = _subscription_stock()
        self.assertEqual(actual,_subscription_stock(reference=True))
        self.assertEqual(actual["duplicate_provider_refs"],2)
        self.assertEqual(actual["provider_missing_refs"],2)
        self.assertEqual(actual["without_lifecycle"],1)
        self.assertEqual(actual["lifecycle_drift"],0)
        SubscriptionLifecycleEvent.objects.filter(pk=newer.pk).update(current_state={**state,"status":None})
        # Null/missing JSON keys are drift, not a matching state.
        self.assertEqual(_subscription_stock()["lifecycle_drift"],1)
        self.assertEqual(_subscription_stock(),_subscription_stock(reference=True))

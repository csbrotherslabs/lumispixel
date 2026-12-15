"""Cross-module financial contracts and query-budget acceptance."""
from datetime import timedelta
from decimal import Decimal

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Plan, PlanPrice, Subscription, AIUsageAccount
from apps.billing.services import customer_can_select
from apps.clients.models import Client, ClientInvoice, ClientSession, InvoicePayment
from apps.dashboard.financial_actions import add_credit, use_credit, record_payment
from apps.dashboard.financial_bulk import run_bulk_action, csv_bytes
from apps.dashboard.financial_automation import outstanding_booking, financial_metrics
from apps.dashboard.invoices import queue_invoice_email, validate_booking_invoice
from apps.dashboard.schedule_mutations import validate_booking_financial_change
from apps.notifications.lifecycle import eligible
from .financial_history import history_report
from .financial_operations import financial_report
from .intelligence_snapshots import _current_day, sync_registry
from .intelligence_history import load_financial_history
from .models import MetricAggregationRun, MetricSnapshot


class FinancialHardeningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="iw9d-admin@example.invalid", password="test")
        cls.owner = User.objects.create_user(email="iw9d-owner@example.invalid", password="test",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        cls.profile = PhotographerProfile.objects.create(user=cls.owner, slug="iw9d-studio",
            onboarding_completed=True, default_currency="USD")
        cls.customer = Client.objects.create(photographer=cls.profile, first_name="Financial customer",
            email="iw9d-client@example.invalid")

    def invoice(self, currency="USD", status="sent", booking=None):
        return ClientInvoice.objects.create(photographer=self.profile, client=self.customer,
            currency=currency, total=Decimal("100"), status=status, booking=booking,
            due_date=timezone.localdate()-timedelta(days=1))

    def apply(self, invoice, amount="20"):
        credit, _ = add_credit(self.profile, {"client": self.customer.pk, "invoice": invoice.pk,
            "amount": amount, "reason": "Service recovery"})
        use_credit(self.profile, credit.pk, amount, submission_key="apply")
        invoice.refresh_from_db()
        return credit

    def booking(self):
        return ClientSession.objects.create(photographer=self.profile, client=self.customer,
            session_type="Portrait", starts_at=timezone.now()+timedelta(days=1), status="confirmed",
            pricing_confirmed=True, booking_value=Decimal("100"), payment_currency="USD",
            balance_due_date=timezone.localdate()+timedelta(days=1))

    def test_crm_and_invoice_hub_are_currency_safe_and_credit_aware(self):
        usd = self.invoice()
        self.apply(usd)
        self.invoice("EUR")
        self.invoice(status="draft")
        self.client.force_login(self.owner)
        response = self.client.get(reverse("photographer_workspace:clients"), {"q": "Financial customer"})
        self.assertContains(response, "USD 80.00")
        self.assertNotContains(response, "USD 180.00")
        response = self.client.get(reverse("photographer_workspace:invoices"))
        self.assertEqual(response.status_code, 200)
        totals = {row["currency"]: row for row in response.context["invoice_financial_totals"]}
        self.assertEqual(totals["USD"]["balance"], Decimal("80"))
        self.assertEqual(totals["EUR"]["balance"], Decimal("100"))
        self.assertEqual(totals["USD"]["paid"], 0)
        self.assertEqual(financial_metrics()["late_payments"], 2)

    def test_queued_invoice_email_invalidated_by_partial_credit(self):
        invoice = self.invoice()
        delivery = queue_invoice_email(invoice, self.profile, purpose="reminder")
        self.assertTrue(eligible(delivery))
        self.assertEqual(Decimal(delivery.lifecycle_context["balance"]), Decimal("100"))
        self.apply(invoice)
        self.assertFalse(eligible(delivery))
        legacy = delivery
        legacy.lifecycle_context = dict(delivery.lifecycle_context)
        legacy.lifecycle_context.pop("balance")
        self.assertFalse(eligible(legacy))

    def test_booking_invoice_agreed_terms_guard(self):
        booking = self.booking()
        invoice = self.invoice(booking=booking)
        with self.assertRaises(ValidationError):
            validate_booking_invoice(booking, self.profile, self.customer, "USD", Decimal("1"))
        with self.assertRaises(ValidationError):
            validate_booking_financial_change(booking, {"payment_currency": "EUR"})
        with self.assertRaises(ValidationError):
            validate_booking_financial_change(booking, {"booking_value": Decimal("99")})
        validate_booking_financial_change(booking, {"booking_value": Decimal("120")})
        self.apply(invoice, "100")
        self.assertEqual(outstanding_booking(booking), Decimal("0"))
        ClientInvoice.objects.filter(pk=invoice.pk).update(currency="EUR")
        self.assertIsNone(outstanding_booking(booking))
        self.assertIsNone(financial_metrics()["late_payments"])

    def test_bulk_draft_with_financial_evidence_cannot_be_voided(self):
        draft = self.invoice(status="draft")
        InvoicePayment.objects.create(photographer=self.profile, invoice=draft, amount=Decimal("1"), status="pending")
        with self.assertRaises(ValidationError):
            run_bulk_action(self.profile, [f"invoice-{draft.pk}"], "void")
        draft.refresh_from_db()
        self.assertEqual(draft.status, "draft")
        self.assertEqual(draft.payments.count(), 1)

    def test_csv_formula_prefix_is_neutralized(self):
        output = csv_bytes([{"client": "=HYPERLINK(1)", "gross_amount": Decimal("-12.00")}],
            ["client", "gross_amount"]).decode("utf-8-sig")
        self.assertIn("'=HYPERLINK(1)", output)
        self.assertIn("-12.00", output)

    def test_admin_finance_writes_and_catalog_checkout_are_blocked(self):
        request = RequestFactory().get("/admin/")
        request.user = self.admin
        for model in (ClientInvoice, Plan, PlanPrice, Subscription, AIUsageAccount):
            model_admin = admin.site._registry[model]
            self.assertFalse(model_admin.has_add_permission(request))
            self.assertFalse(model_admin.has_change_permission(request))
            self.assertFalse(model_admin.has_delete_permission(request))
        pro = Plan.objects.get(code="pro")
        pro.customer_selectable = True
        self.assertFalse(customer_can_select(pro))

    def test_history_query_budget_and_authorization(self):
        defs = sync_registry()
        now = timezone.now()
        today = _current_day(now)
        run = MetricAggregationRun.objects.create(requested_start=today.start-timedelta(days=1),
            requested_end=today.start, status="partial", finished_at=now)
        MetricSnapshot.objects.create(definition=defs["finance.outstanding"], run=run, dimension="USD",
            value=10, status="measured", calculated_at=now, period_start=today.start, period_end=today.end)
        for window in ("7", "90"):
            with CaptureQueriesContext(connection) as probe:
                report = history_report(self.admin, "photographer", window, "USD")
            self.assertLessEqual(len(probe), 5)
            self.assertEqual(next(r for r in report["current"] if r["key"]=="finance.outstanding")["value"], 10)
            self.assertEqual(sum("internal_ops_metricsnapshot" in q["sql"].lower() for q in probe.captured_queries), 1)
        with self.assertRaises(PermissionDenied):
            load_financial_history(self.owner, ("finance.outstanding",), (today,), "USD")

    def test_live_and_snapshot_balance_grain_agree(self):
        from .intelligence_finance import financial_readings
        from .intelligence_contracts import Period
        usd = self.invoice()
        self.apply(usd)
        self.invoice("EUR")
        now = timezone.now()
        report = financial_report(self.admin)
        data = {(r.key, r.dimension): r.value for r in financial_readings(self.admin, Period(now-timedelta(days=1), now))}
        self.assertTrue(report["valid"])
        for row in report["currencies"]:
            self.assertEqual(data["finance.outstanding", row["currency"]], row["outstanding"])
            self.assertEqual(row["outstanding"], row["overdue"]+row["upcoming"]+row["undated"])


    def test_bulk_selection_limit_and_unknown_booking_cash_evidence(self):
        from apps.dashboard.financial_bulk import parse_record_ids
        with self.assertRaises(ValidationError):
            parse_record_ids([f"invoice-{i}" for i in range(1,202)])
        booking = self.booking()
        invoice = self.invoice(booking=booking)
        ClientInvoice.objects.filter(pk=invoice.pk).update(amount_paid=10)
        self.assertIsNone(outstanding_booking(booking))

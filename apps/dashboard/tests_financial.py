from datetime import date, datetime
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.clients.models import (
    Client,
    ClientInvoice,
    ClientSession,
    CreditApplication,
    InvoiceCredit,
    InvoicePayment,
    PaymentRefund,
)
from apps.dashboard.financial import ZERO, date_window, financial_summary, format_currency
from apps.dashboard.financial_analytics import _grouping, _labels


class FinancialSelectorTests(SimpleTestCase):
    def test_currency_formatter_uses_decimal_values_and_handles_empty(self):
        self.assertEqual(format_currency(Decimal("1234.505"), "USD"), "$1,234.51")
        self.assertEqual(format_currency(Decimal("-12.10"), "EUR"), "-€12.10")
        self.assertEqual(format_currency(None, "USD"), "—")

    def test_month_window_includes_matching_previous_period(self):
        window = date_window("this_month", date(2026, 7, 31))
        self.assertEqual((window.start, window.end), (date(2026, 7, 1), date(2026, 7, 31)))
        self.assertEqual((window.previous_start, window.previous_end), (date(2026, 6, 1), date(2026, 6, 30)))

    def test_all_time_has_no_artificial_comparison_window(self):
        window = date_window("all_time", date(2026, 7, 31))
        self.assertIsNone(window.start)
        self.assertIsNone(window.previous_end)

    def test_chart_grouping_adapts_to_selected_range_length(self):
        self.assertEqual(_grouping(date(2026, 7, 1), date(2026, 7, 31))[0], "daily")
        self.assertEqual(_grouping(date(2026, 1, 1), date(2026, 4, 30))[0], "weekly")
        self.assertEqual(_grouping(date(2025, 1, 1), date(2026, 7, 31))[0], "monthly")

    def test_chart_labels_are_portable(self):
        self.assertEqual(_labels(date(2026, 7, 1), 2, "daily"), ["Jul 1", "Jul 2"])
        self.assertEqual(_labels(date(2026, 1, 1), 2, "monthly"), ["Jan 2026", "Feb 2026"])


class FinancialDatabaseSelectorTests(TestCase):
    today = date(2026, 7, 31)

    def profile(self, suffix):
        user = User.objects.create_user(
            email=f"{suffix}@example.com",
            password="test",
            email_verified=True,
            account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
        )
        return PhotographerProfile.objects.create(user=user, slug=suffix, onboarding_completed=True)

    def invoice(self, profile, suffix="one", **values):
        client = Client.objects.create(photographer=profile, first_name=suffix)
        created = values.pop("created", self.today)
        invoice = ClientInvoice.objects.create(
            photographer=profile,
            client=client,
            total=values.pop("total", Decimal("500.00")),
            **values,
        )
        ClientInvoice.objects.filter(pk=invoice.pk).update(
            created_at=timezone.make_aware(datetime.combine(created, datetime.min.time()))
        )
        return invoice

    def test_cash_refunds_credits_partial_balance_and_booking_value_are_distinct(self):
        profile = self.profile("finance")
        invoice = self.invoice(profile, status=ClientInvoice.Status.PARTIALLY_PAID, due_date=date(2026, 7, 1))
        payment = InvoicePayment.objects.create(
            photographer=profile,
            invoice=invoice,
            amount=Decimal("200.00"),
            paid_at=timezone.make_aware(datetime(2026, 7, 10)),
        )
        PaymentRefund.objects.create(
            photographer=profile,
            payment=payment,
            amount=Decimal("25.00"),
            refunded_at=timezone.make_aware(datetime(2026, 7, 12)),
        )
        credit = InvoiceCredit.objects.create(
            photographer=profile, invoice=invoice, amount=Decimal("50.00"),
            original_amount=Decimal("50.00"), remaining_amount=Decimal("0.00"),
            status=InvoiceCredit.Status.APPLIED,
        )
        application = CreditApplication.objects.create(credit=credit, amount=Decimal("50.00"), currency="USD")
        CreditApplication.objects.filter(pk=application.pk).update(applied_at=timezone.make_aware(datetime(2026, 7, 15)))
        ClientInvoice.objects.filter(pk=invoice.pk).update(amount_paid=Decimal("175.00"))
        ClientSession.objects.create(
            photographer=profile,
            client=invoice.client,
            session_type="Wedding",
            starts_at=timezone.make_aware(datetime(2026, 7, 20)),
            status=ClientSession.Status.CONFIRMED,
            booking_value=Decimal("900.00"),
            pricing_confirmed=True,
            payment_currency="USD",
            balance_due_date=date(2026, 7, 20),
        )
        # Different currencies and legacy amounts with unknown currency must
        # not be folded into the USD booking total.
        for currency, amount, confirmed in (("EUR", "400.00", True), ("", "300.00", False)):
            ClientSession.objects.create(
                photographer=profile,
                client=invoice.client,
                session_type="Portrait",
                starts_at=timezone.make_aware(datetime(2026, 7, 21)),
                status=ClientSession.Status.CONFIRMED,
                booking_value=Decimal(amount),
                pricing_confirmed=confirmed,
                payment_currency=currency,
                balance_due_date=date(2026, 7, 21) if confirmed else None,
            )

        values = financial_summary(profile, "this_month", today=self.today)["values"]
        self.assertEqual(values["collected"], Decimal("200.00"))
        self.assertEqual(values["refunds"], Decimal("25.00"))
        self.assertEqual(values["net_revenue"], Decimal("175.00"))
        self.assertEqual(values["credits"], Decimal("50.00"))
        self.assertEqual(values["outstanding"], Decimal("275.00"))
        self.assertEqual(values["overdue"], Decimal("275.00"))
        self.assertEqual(values["booking_value"], Decimal("900.00"))
        eur_values = financial_summary(profile, "this_month", currency="EUR", today=self.today)["values"]
        self.assertEqual(eur_values["booking_value"], Decimal("400.00"))

    def test_status_date_and_studio_isolation_exclude_invalid_records(self):
        profile, other = self.profile("owner"), self.profile("other")
        invoice = self.invoice(profile, status=ClientInvoice.Status.SENT)
        other_invoice = self.invoice(other, suffix="private", total=Decimal("999.00"), status=ClientInvoice.Status.SENT)
        InvoicePayment.objects.create(
            photographer=profile,
            invoice=invoice,
            amount=Decimal("80.00"),
            status=InvoicePayment.Status.FAILED,
        )
        InvoicePayment.objects.create(photographer=other, invoice=other_invoice, amount=Decimal("999.00"))
        self.invoice(profile, suffix="draft", total=Decimal("700.00"), status=ClientInvoice.Status.DRAFT)
        self.invoice(
            profile,
            suffix="old",
            total=Decimal("600.00"),
            status=ClientInvoice.Status.SENT,
            created=date(2026, 6, 1),
        )

        values = financial_summary(profile, "this_month", today=self.today)["values"]
        self.assertEqual(values["invoice_value"], Decimal("500.00"))
        self.assertEqual(values["collected"], ZERO)

    def test_empty_dataset_returns_decimal_zeroes(self):
        values = financial_summary(self.profile("empty"), "this_month", today=self.today)["values"]
        for key in (
            "invoice_value",
            "collected",
            "refunds",
            "credits",
            "net_revenue",
            "outstanding",
            "overdue",
            "booking_value",
        ):
            self.assertEqual(values[key], ZERO)

    def test_kpi_change_semantics_are_not_inferred_from_direction_alone(self):
        profile = self.profile("semantic-kpis")
        previous_invoice = self.invoice(
            profile,
            suffix="previous",
            total=Decimal("200.00"),
            created=date(2026, 6, 1),
            status=ClientInvoice.Status.PARTIALLY_PAID,
            due_date=date(2026, 6, 15),
        )
        current_invoice = self.invoice(
            profile,
            suffix="current",
            total=Decimal("700.00"),
            status=ClientInvoice.Status.PARTIALLY_PAID,
            due_date=date(2026, 7, 1),
        )
        previous_payment = InvoicePayment.objects.create(
            photographer=profile,
            invoice=previous_invoice,
            amount=Decimal("100.00"),
            paid_at=timezone.make_aware(datetime(2026, 6, 10)),
        )
        current_payment = InvoicePayment.objects.create(
            photographer=profile,
            invoice=current_invoice,
            amount=Decimal("500.00"),
            paid_at=timezone.make_aware(datetime(2026, 7, 10)),
        )
        PaymentRefund.objects.create(
            photographer=profile,
            payment=previous_payment,
            amount=Decimal("10.00"),
            refunded_at=timezone.make_aware(datetime(2026, 6, 12)),
        )
        PaymentRefund.objects.create(
            photographer=profile,
            payment=current_payment,
            amount=Decimal("50.00"),
            refunded_at=timezone.make_aware(datetime(2026, 7, 12)),
        )

        cards = {
            card["title"]: card
            for card in financial_summary(profile, "this_month", today=self.today)["cards"]
        }
        self.assertEqual(cards["Payments Received"]["change_variant"], "success")
        self.assertEqual(cards["Payments Received"]["display_trend"], "increase")
        self.assertEqual(cards["Total Refunded"]["change_variant"], "danger")
        self.assertEqual(cards["Total Refunded"]["display_trend"], "increase")

    def test_transactions_page_exposes_real_summary_and_active_navigation(self):
        profile = self.profile("transactions")
        self.client.force_login(profile.user)
        response = self.client.get(reverse("photographer_workspace:transactions"), {"range": "this_year"})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "photographer_workspace/financial/transactions.html")
        self.assertEqual(response.context["range_key"], "this_year")
        self.assertEqual(len(response.context["transaction_summary"]), 4)
        financial_group = next(group for group in response.context["workspace_nav"] if group["title"] == "Financial")
        transactions_item = next(item for item in financial_group["items"] if item["title"] == "Transactions")
        self.assertTrue(transactions_item["active"])

    def test_transactions_filters_are_bookmarkable_and_preserved_across_views(self):
        profile = self.profile("filtered-transactions")
        self.client.force_login(profile.user)
        response = self.client.get(
            reverse("photographer_workspace:transactions"),
            {"view": "payments", "q": "INV-42", "status": "completed", "amount_min": "100"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["transaction_view"], "payments")
        self.assertEqual(response.context["active_filter_count"], 3)

        views = {item["value"]: item for item in response.context["transaction_views"]}
        self.assertIn("invoices", views)
        self.assertIn("payments", views)
        self.assertIn("refunds", views)
        self.assertIn("q=INV-42", views["invoices"]["url"])
        self.assertIn("status=completed", views["invoices"]["url"])
        self.assertIn("amount_min=100", views["invoices"]["url"])

        active_filters = response.context["active_filters"]
        self.assertEqual({item["key"] for item in active_filters}, {"q", "status", "amount_min"})
        self.assertEqual(next(item for item in active_filters if item["key"] == "q")["value"], "INV-42")
        self.assertEqual(next(item for item in active_filters if item["key"] == "status")["value"], "completed")
        self.assertEqual(next(item for item in active_filters if item["key"] == "amount_min")["value"], "100")

    def test_unified_transactions_are_decimal_backed_sorted_and_paginated(self):
        profile = self.profile("unified-transactions")
        invoice = self.invoice(profile, status=ClientInvoice.Status.PARTIALLY_PAID, total=Decimal("125.50"))
        payment = InvoicePayment.objects.create(photographer=profile, invoice=invoice, amount=Decimal("75.25"))
        PaymentRefund.objects.create(photographer=profile, payment=payment, amount=Decimal("10.10"))
        InvoiceCredit.objects.create(photographer=profile, invoice=invoice, amount=Decimal("5.15"))
        self.client.force_login(profile.user)

        response = self.client.get(
            reverse("photographer_workspace:transactions"),
            {"range": "all_time", "sort": "amount", "direction": "desc", "page_size": "10"},
        )
        records = response.context["transaction_records"]
        self.assertEqual(records["total"], 4)
        self.assertTrue(all(isinstance(row["sort_amount"], Decimal) for row in records["rows"]))
        self.assertEqual([row["type"] for row in records["rows"]], ["invoice", "payment", "credit", "refund"])
        self.assertEqual(next(row for row in records["rows"] if row["type"] == "refund")["gross"], "-$10.10")

    def test_unified_transactions_support_record_filter_and_filtered_empty_state(self):
        profile = self.profile("transaction-filtering")
        self.invoice(profile, status=ClientInvoice.Status.SENT)
        self.client.force_login(profile.user)
        response = self.client.get(
            reverse("photographer_workspace:transactions"),
            {"range": "all_time", "record_type": "payment"},
        )
        self.assertEqual(response.context["transaction_records"]["total"], 0)
        self.assertEqual(response.context["transaction_state"], "empty")

    def test_record_detail_is_owner_scoped(self):
        owner, intruder = self.profile("drawer-private"), self.profile("drawer-intruder")
        private_invoice = self.invoice(owner, suffix="private-client")
        self.client.force_login(intruder.user)
        response = self.client.get(
            reverse("photographer_workspace:financial_record_detail", args=["invoice", private_invoice.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_transactions_include_direct_link_and_accessible_drawer_shell(self):
        profile = self.profile("drawer-shell")
        invoice = self.invoice(profile, status=ClientInvoice.Status.SENT)
        self.client.force_login(profile.user)
        response = self.client.get(
            reverse("photographer_workspace:transactions"),
            {"range": "all_time", "invoice": invoice.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"?invoice={invoice.pk}")
        self.assertContains(response, 'role="dialog"')
        self.assertContains(response, 'aria-modal="true"')
        self.assertContains(response, "financial_record_drawer.js")

    def test_full_payment_record_redesign_preserves_amount_status_and_links(self):
        profile = self.profile("payment-detail-refresh")
        invoice = self.invoice(profile)
        payment = InvoicePayment.objects.create(
            photographer=profile, invoice=invoice, amount=Decimal("1000.00"),
            processor_fee=Decimal("0.00"), status=InvoicePayment.Status.CANCELED,
            method=InvoicePayment.Method.CASH,
        )
        self.client.force_login(profile.user)
        url = reverse("photographer_workspace:financial_record_detail", args=["payment", payment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "photographer_workspace/financial/record_page.html")
        self.assertContains(response, 'id="workspace-page-title"')
        self.assertContains(response, "Recorded payment amount")
        self.assertContains(response, "not counted as a completed payment")
        self.assertContains(response, "$1,000.00")
        self.assertContains(response, "Financial summary")
        self.assertContains(response, "Back to transactions")
        self.assertContains(response, "invoice_detail_refresh.css")
        self.assertContains(response, "inv-hero")
        self.assertContains(response, 'aria-label="Payment sections"')
        self.assertContains(response, "Net recorded amount")
        self.assertContains(response, "Manage invoice payments")
        self.assertNotContains(response, "lp-financial-detail__hero")
        self.assertContains(self.client.get(url + "?tab=related"), 'href="?tab=related" aria-current="page"')
        self.assertContains(self.client.get(url + "?tab=notes"), 'href="?tab=notes" aria-current="page"')
        self.assertContains(self.client.get(url + "?tab=unknown"), 'href="?tab=payment" aria-current="page"')
        self.assertContains(response, reverse("photographer_workspace:invoice_view", args=[invoice.pk]))
        self.assertContains(response, "not a payment-only audit log")
        self.assertNotContains(response, "lpw-preview-hero")
        preview = self.client.get(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(preview.status_code, 200)
        self.assertIn("lpw-preview-hero", preview.json()["html"])
        self.assertNotIn("lp-financial-detail__hero", preview.json()["html"])

    def test_full_refund_and_credit_records_use_shared_detail_layout(self):
        profile = self.profile("other-record-refresh")
        invoice = self.invoice(profile)
        payment = InvoicePayment.objects.create(
            photographer=profile, invoice=invoice, amount=Decimal("100.00"),
        )
        refund = PaymentRefund.objects.create(
            photographer=profile, payment=payment, amount=Decimal("15.00"),
            status=PaymentRefund.Status.PENDING,
        )
        credit = InvoiceCredit.objects.create(
            photographer=profile, invoice=invoice, amount=Decimal("25.00"),
        )
        self.client.force_login(profile.user)
        for kind, record, message in (
            ("refund", refund, "not counted as a completed refund"),
            ("credit", credit, "non-cash adjustment"),
        ):
            with self.subTest(kind=kind):
                response = self.client.get(reverse("photographer_workspace:financial_record_detail", args=[kind, record.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, message)
                self.assertContains(response, "financial_record_page.css")
        self.assertRedirects(
            self.client.get(reverse("photographer_workspace:financial_record_detail", args=["invoice", invoice.pk])),
            reverse("photographer_workspace:invoice_view", args=[invoice.pk]),
            fetch_redirect_response=False,
        )

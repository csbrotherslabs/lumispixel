from apps.notifications.models import EmailDelivery
from apps.notifications.email_delivery import deliver_email
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.clients.models import Client, ClientInvoice, InvoiceActivity, InvoicePayment
from apps.dashboard.invoices import next_invoice_number


class InvoiceWorkspaceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="invoice@example.com",
            password="test",
            email_verified=True,
            account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
        )
        self.profile = PhotographerProfile.objects.create(
            user=self.user,
            slug="invoice-studio",
            onboarding_completed=True,
        )
        self.client_record = Client.objects.create(
            photographer=self.profile,
            first_name="Riley",
            email="riley@example.com",
        )
        self.client.force_login(self.user)

    def payload(self, **changes):
        data = {
            "client": self.client_record.pk,
            "issue_date": "2026-07-31",
            "due_date": "2026-08-30",
            "payment_terms": "30",
            "currency": "USD",
            "delivery_email": "on",
            "reminders_enabled": "on",
            "item_type[]": ["session", "travel"],
            "item_description[]": ["Portrait session", "Travel"],
            "item_quantity[]": ["2", "1"],
            "item_unit_price[]": ["125.55", "40.00"],
            "item_discount[]": ["10", "0"],
            "item_tax[]": ["8.25", "0"],
            "intent": "draft",
        }
        data.update(changes)
        return data

    def test_server_calculates_decimal_totals_instead_of_accepting_client_total(self):
        # Numbering uses the creation date, independently of the submitted issue date.
        with patch("apps.dashboard.invoices.timezone.localdate", return_value=date(2026, 7, 31)):
            response = self.client.post(
                reverse("photographer_workspace:invoice_create"),
                self.payload(total="0.01"),
            )
        self.assertEqual(response.status_code, 302)
        invoice = ClientInvoice.objects.get()
        self.assertEqual(invoice.subtotal, Decimal("291.10"))
        self.assertEqual(invoice.discount_total, Decimal("25.11"))
        self.assertEqual(invoice.tax_total, Decimal("18.64"))
        self.assertEqual(invoice.total, Decimal("284.63"))
        self.assertEqual(invoice.line_items.count(), 2)
        self.assertEqual(invoice.invoice_number, "INV-2026-0001")

    def test_invoice_number_sequence_restarts_at_year_boundary(self):
        ClientInvoice.objects.create(
            photographer=self.profile, client=self.client_record, invoice_number="INV-2026-0001",
            total=Decimal("10.00"),
        )
        with patch("apps.dashboard.invoices.timezone.localdate", return_value=date(2026, 12, 31)):
            self.assertEqual(next_invoice_number(self.profile), "INV-2026-0002")
        with patch("apps.dashboard.invoices.timezone.localdate", return_value=date(2027, 1, 1)):
            self.assertEqual(next_invoice_number(self.profile), "INV-2027-0001")

    def test_create_page_exposes_required_builder_hooks(self):
        response = self.client.get(reverse("photographer_workspace:invoice_create"))

        self.assertEqual(response.status_code, 200)
        for hook in (
            "data-ready-send",
            "data-schedule-balance",
            "data-preview-dialog",
            'aria-label="Line item total"',
        ):
            self.assertContains(response, hook)
        self.assertContains(response, reverse("photographer_workspace:invoices"))

    def test_edit_page_uses_existing_invoice_record(self):
        invoice = ClientInvoice.objects.create(
            photographer=self.profile,
            client=self.client_record,
            invoice_number="INV-EDIT",
            total=Decimal("10.00"),
        )

        response = self.client.get(reverse("photographer_workspace:invoice_edit", args=[invoice.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, invoice.invoice_number)

    def test_draft_reopens_with_items_and_can_be_sent(self):
        response = self.client.post(reverse("photographer_workspace:invoice_create"), self.payload())
        self.assertEqual(response.status_code, 302)
        invoice = ClientInvoice.objects.get()
        self.assertEqual(invoice.status, ClientInvoice.Status.DRAFT)

        response = self.client.get(reverse("photographer_workspace:invoice_edit", args=[invoice.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Portrait session")
        self.assertContains(response, "Travel")

        response = self.client.post(
            reverse("photographer_workspace:invoice_edit", args=[invoice.pk]),
            self.payload(intent="send"),
        )
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, ClientInvoice.Status.SENT)
        self.assertEqual(invoice.total, Decimal("284.63"))

    def test_send_delivers_plain_and_html_invoice_email_to_client(self):
        response = self.client.post(
            reverse("photographer_workspace:invoice_create"),
            self.payload(intent="send", client_notes="Thank you for choosing our studio."),
        )

        self.assertEqual(response.status_code, 302)
        invoice = ClientInvoice.objects.get()
        self.assertEqual(invoice.status, ClientInvoice.Status.SENT)
        self.assertIsNotNone(invoice.sent_at)
        delivery = EmailDelivery.objects.get(lifecycle_kind="invoice.email")
        self.assertEqual(delivery.status, EmailDelivery.Status.PENDING)
        self.assertEqual(delivery.recipients, [self.client_record.email])
        self.assertTrue(deliver_email(delivery.pk))
        self.assertEqual(len(mail.outbox), 1)

        message = mail.outbox[0]
        self.assertEqual(message.to, [self.client_record.email])
        self.assertIn(invoice.invoice_number, message.subject)
        self.assertIn(invoice.invoice_number, message.body)
        self.assertIn("USD 284.63", message.body)
        self.assertIn("Thank you for choosing our studio.", message.body)
        self.assertEqual(len(message.alternatives), 1)
        html, mimetype = message.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn(invoice.invoice_number, html)
        self.assertIn("USD 284.63", html)
        self.assertNotIn("/workspace/", message.body)
        self.assertNotIn("/workspace/", html)
        self.assertEqual(InvoiceActivity.objects.get().action, "email_queued")

    def test_queue_failure_rolls_back_invoice_changes_and_sent_activity(self):
        self.client.post(reverse("photographer_workspace:invoice_create"), self.payload())
        invoice = ClientInvoice.objects.get()
        original_total = invoice.total
        original_activity_count = InvoiceActivity.objects.count()

        with patch("apps.notifications.email_delivery.queue_transactional_email", side_effect=ValueError("queue unavailable")):
            response = self.client.post(
                reverse("photographer_workspace:invoice_edit", args=[invoice.pk]),
                self.payload(
                    intent="send",
                    client_notes="This change must roll back.",
                    **{"item_unit_price[]": ["200.00", "40.00"]},
                ),
            )

        self.assertEqual(response.status_code, 400)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, ClientInvoice.Status.DRAFT)
        self.assertIsNone(invoice.sent_at)
        self.assertEqual(invoice.total, original_total)
        self.assertEqual(invoice.client_notes, "")
        self.assertEqual(InvoiceActivity.objects.count(), original_activity_count)
        self.assertFalse(InvoiceActivity.objects.filter(action="sent").exists())
        self.assertFalse(EmailDelivery.objects.filter(lifecycle_kind="invoice.email").exists())

    def test_invalid_item_is_rejected_without_partial_invoice(self):
        response = self.client.post(
            reverse("photographer_workspace:invoice_create"),
            self.payload(**{"item_quantity[]": ["-1", "1"]}),
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ClientInvoice.objects.exists())

    def test_send_records_activity_and_paid_invoice_cannot_be_voided(self):
        self.client.post(
            reverse("photographer_workspace:invoice_create"),
            self.payload(intent="send"),
        )
        invoice = ClientInvoice.objects.get()
        self.assertEqual(invoice.status, ClientInvoice.Status.SENT)
        self.assertEqual(InvoiceActivity.objects.get().action, "email_queued")

        review = self.client.post(reverse("photographer_workspace:invoice_action", args=[invoice.pk, "payment_review"]), {"amount": invoice.total})
        self.client.post(reverse("photographer_workspace:invoice_action", args=[invoice.pk, "payment"]), {"review_token": review.context["review_token"], "intent": "send"})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, ClientInvoice.Status.PAID)

        self.client.post(reverse("photographer_workspace:invoice_action", args=[invoice.pk, "void"]))
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, ClientInvoice.Status.PAID)
        self.assertEqual(InvoicePayment.objects.count(), 1)

    def test_other_studio_cannot_view_invoice(self):
        invoice = ClientInvoice.objects.create(
            photographer=self.profile,
            client=self.client_record,
            invoice_number="INV-2026-9999",
            total=Decimal("10"),
        )
        other_user = User.objects.create_user(
            email="other-invoice@example.com",
            password="test",
            email_verified=True,
            account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
        )
        PhotographerProfile.objects.create(
            user=other_user,
            slug="other-invoice",
            onboarding_completed=True,
        )
        self.client.force_login(other_user)

        response = self.client.get(reverse("photographer_workspace:invoice_view", args=[invoice.pk]))

        self.assertEqual(response.status_code, 404)

    def test_invoice_hub_empty_and_filtered_requests_render(self):
        url = reverse("photographer_workspace:invoices")
        self.assertEqual(self.client.get(url).status_code, 200)

        ClientInvoice.objects.create(
            photographer=self.profile,
            client=self.client_record,
            invoice_number="INV-OPEN",
            total=Decimal("125.00"),
            status=ClientInvoice.Status.SENT,
        )
        filtered = self.client.get(url, {"q": "does-not-exist"})
        self.assertEqual(filtered.status_code, 200)
        self.assertNotContains(filtered, "INV-OPEN")

    def test_invoice_hub_filters_overdue_and_keeps_tenant_isolation(self):
        overdue = ClientInvoice.objects.create(
            photographer=self.profile,
            client=self.client_record,
            invoice_number="INV-OVERDUE",
            total=Decimal("250.00"),
            status=ClientInvoice.Status.SENT,
            due_date=timezone.localdate() - timedelta(days=2),
        )
        ClientInvoice.objects.create(
            photographer=self.profile,
            client=self.client_record,
            invoice_number="INV-FUTURE",
            total=Decimal("100.00"),
            status=ClientInvoice.Status.SENT,
            due_date=timezone.localdate() + timedelta(days=2),
        )
        other_user = User.objects.create_user(
            email="private@example.com",
            password="test",
            email_verified=True,
            account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
        )
        other_profile = PhotographerProfile.objects.create(
            user=other_user,
            slug="private-studio",
            onboarding_completed=True,
        )
        other_client = Client.objects.create(photographer=other_profile, first_name="Private")
        ClientInvoice.objects.create(
            photographer=other_profile,
            client=other_client,
            invoice_number="PRIVATE-INVOICE",
            total=Decimal("9999"),
            status=ClientInvoice.Status.SENT,
        )

        response = self.client.get(
            reverse("photographer_workspace:invoices"),
            {"status": "overdue"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, overdue.invoice_number)
        self.assertNotContains(response, "INV-FUTURE")
        self.assertNotContains(response, "PRIVATE-INVOICE")

    def test_payment_submission_replay_does_not_double_record(self):
        self.client.post(reverse("photographer_workspace:invoice_create"), self.payload(intent="send"))
        invoice = ClientInvoice.objects.get()
        url = reverse("photographer_workspace:invoice_action", args=[invoice.pk, "payment"])
        review = self.client.post(reverse("photographer_workspace:invoice_action", args=[invoice.pk, "payment_review"]), {"amount": "50.00", "submission_key": "invoice-payment-replay"})
        payload = {"review_token": review.context["review_token"], "intent": "send"}
        self.client.post(url, payload)
        self.client.post(url, payload)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_paid, Decimal("50.00"))
        self.assertEqual(InvoicePayment.objects.filter(invoice=invoice).count(), 1)

    def test_nonfinite_payment_and_line_item_are_rejected(self):
        response = self.client.post(reverse("photographer_workspace:invoice_create"),
                                    self.payload(**{"item_quantity[]": ["NaN", "1"]}))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ClientInvoice.objects.exists())
        self.client.post(reverse("photographer_workspace:invoice_create"), self.payload(intent="send"))
        invoice = ClientInvoice.objects.get()
        self.client.post(reverse("photographer_workspace:invoice_action", args=[invoice.pk, "payment_review"]),
                         {"amount": "NaN"})
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_paid, Decimal("0.00"))
        self.assertFalse(InvoicePayment.objects.exists())


    def test_saved_payment_review_edit_and_deferred_receipt(self):
        self.client.post(reverse("photographer_workspace:invoice_create"), self.payload(intent="send"))
        invoice = ClientInvoice.objects.get()
        url = lambda action: reverse("photographer_workspace:invoice_action", args=[invoice.pk, action])
        data = {"amount": "50.00", "method": "cash", "submission_key": "saved-review"}
        first = self.client.post(url("payment_review"), data)
        draft = InvoicePayment.objects.get()
        self.assertEqual(draft.status, "pending")
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_paid, Decimal("0"))
        self.assertFalse(EmailDelivery.objects.filter(lifecycle_kind="payment.receipt").exists())
        second = self.client.post(url("payment_review"), {**data, "amount": "40.00"})
        self.client.post(url("payment"), {"review_token": first.context["review_token"], "intent": "send"})
        draft.refresh_from_db()
        self.assertEqual(draft.status, "pending")
        payload = {"review_token": second.context["review_token"], "intent": "save"}
        self.client.post(url("payment"), payload)
        self.client.post(url("payment"), payload)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_paid, Decimal("40"))
        self.assertFalse(EmailDelivery.objects.filter(lifecycle_kind="payment.receipt").exists())
        for _ in range(2):
            self.client.post(url("receipt"), {"payment_id": draft.pk})
        delivery = EmailDelivery.objects.get(lifecycle_kind="payment.receipt")
        self.assertEqual(delivery.subject, second.context["receipt"]["subject"])

    def test_discarded_payment_cannot_be_confirmed(self):
        self.client.post(reverse("photographer_workspace:invoice_create"), self.payload(intent="send"))
        invoice = ClientInvoice.objects.get()
        url = lambda action: reverse("photographer_workspace:invoice_action", args=[invoice.pk, action])
        review = self.client.post(url("payment_review"), {"amount": "50"})
        draft = InvoicePayment.objects.get()
        self.client.post(url("payment_discard"), {"payment_id": draft.pk})
        self.client.post(url("payment"), {"review_token": review.context["review_token"], "intent": "send"})
        draft.refresh_from_db()
        invoice.refresh_from_db()
        self.assertEqual(draft.status, "canceled")
        self.assertEqual(invoice.amount_paid, Decimal("0"))
        self.assertFalse(EmailDelivery.objects.filter(lifecycle_kind="payment.receipt").exists())


    def test_other_workspace_cannot_confirm_or_discard_payment(self):
        self.client.post(reverse("photographer_workspace:invoice_create"), self.payload(intent="send"))
        invoice = ClientInvoice.objects.get()
        url = lambda action: reverse("photographer_workspace:invoice_action", args=[invoice.pk, action])
        review = self.client.post(url("payment_review"), {"amount": "50"})
        draft = InvoicePayment.objects.get()
        other = User.objects.create_user(email="other-invoice@example.com", password="test",
            email_verified=True, account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.PHOTOGRAPHER)
        PhotographerProfile.objects.create(user=other, slug="other-invoice-studio", onboarding_completed=True)
        self.client.force_login(other)
        for action, payload in (
            ("payment", {"review_token": review.context["review_token"], "intent": "send"}),
            ("payment_discard", {"payment_id": draft.pk}),
            ("payment_resume", {"payment_id": draft.pk}),
            ("receipt", {"payment_id": draft.pk}),
        ):
            response = self.client.post(url(action), payload)
            self.assertIn(response.status_code, (403, 404))
        draft.refresh_from_db()
        invoice.refresh_from_db()
        self.assertEqual(draft.status, "pending")
        self.assertEqual(invoice.amount_paid, Decimal("0"))
        self.assertFalse(EmailDelivery.objects.filter(lifecycle_kind="payment.receipt").exists())

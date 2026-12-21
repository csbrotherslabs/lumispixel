from django.test import SimpleTestCase
from .email_formatting import branded_html


class BrandedEmailTests(SimpleTestCase):
    def test_plain_text_gets_branded_and_escaped(self):
        html = branded_html(event_key="workflow.gallery.expiry:1", subject="Gallery expires",
                            plain_body="First line\n<script>alert(1)</script>")
        self.assertIn("lumispixel-email-shell:v1", html)
        self.assertIn("Gallery expires", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)

    def test_trusted_fragment_preserved_without_double_escape(self):
        html = branded_html(event_key="payment.receipt:1", subject="Receipt",
                            plain_body="Receipt", html_body="<p>A &amp; B</p>")
        self.assertIn("lumispixel-email-shell:v1", html)
        self.assertIn("<p>A &amp; B</p>", html)
        self.assertNotIn("&amp;amp;", html)

    def test_existing_complete_document_not_nested(self):
        original = "<!doctype html><html><body>Existing</body></html>"
        self.assertEqual(branded_html(event_key="account.verify:1", subject="Verify",
                                    plain_body="Verify", html_body=original), original)


    def test_gallery_expiry_template_is_branded_without_new_access_link(self):
        from datetime import datetime, timezone
        from django.template.loader import render_to_string
        context = {"gallery": {"name": "Sample gallery"}, "studio_name": "Example Studio",
                   "client_name": "Example", "expiry": datetime(2027, 1, 1, tzinfo=timezone.utc)}
        html = render_to_string("galleries/email/expiration_reminder.html", context)
        plain = render_to_string("galleries/email/expiration_reminder.txt", context)
        self.assertIn("lumispixel-email-shell:v1", html)
        self.assertIn("Sample gallery", html)
        self.assertIn("Sample gallery", plain)
        self.assertNotIn("href=", html)

    def test_invoice_reminder_shows_existing_balance_in_both_formats(self):
        from datetime import date
        from decimal import Decimal
        from django.template.loader import render_to_string
        context = {"studio_name": "Example Studio", "purpose": "reminder", "invoice": {
            "invoice_number": "INV-TEST", "client": {"first_name": "Example"},
            "issue_date": date(2026, 12, 1), "due_date": date(2027, 1, 1),
            "currency": "USD", "subtotal": Decimal("1000.00"), "total": Decimal("1000.00"),
            "amount_paid": Decimal("250.00"), "balance": Decimal("750.00"),
        }}
        html = render_to_string("clients/invoices/email/invoice.html", context)
        plain = render_to_string("clients/invoices/email/invoice.txt", context)
        self.assertIn("lumispixel-email-shell:v1", html)
        self.assertIn("A friendly payment reminder", html)
        self.assertIn("USD 750.00", html)
        self.assertIn("Amount due: USD 750.00", plain)
        self.assertIn("Payments received: USD 250.00", plain)

    def test_password_reset_preserves_the_secure_destination(self):
        from django.template.loader import render_to_string
        from django.urls import reverse
        context = {"protocol": "https", "domain": "example.invalid", "uid": "MQ",
                   "token": "test-token", "user": {"first_name": "Example"}}
        html = render_to_string("accounts/email/password_reset_email.html", context)
        url = "https://example.invalid" + reverse("accounts:password-reset-confirm",
                                                    kwargs={"uidb64": "MQ", "token": "test-token"})
        self.assertIn("lumispixel-email-shell:v1", html)
        self.assertEqual(html.count('href="' + url + '"'), 2)

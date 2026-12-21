from django.test import TestCase

from apps.notifications.email_delivery import queue_transactional_email


class TransactionalEmailPayloadTests(TestCase):
    def test_outbox_preserves_html_and_plain_payload(self):
        delivery = queue_transactional_email(
            event_key="booking:22:updated",
            subject="Booking updated",
            plain_body="Plain update",
            html_body="<strong>Update</strong>",
            recipients=["client@example.com"],
        )
        self.assertEqual(delivery.plain_body, "Plain update")
        delivery.refresh_from_db()
        self.assertEqual(delivery.subject, "Booking updated")
        self.assertEqual(delivery.plain_body, "Plain update")
        self.assertEqual(delivery.html_body.count("lumispixel-email-shell:v1"), 1)
        self.assertIn("<strong>Update</strong>", delivery.html_body)
        self.assertNotIn("&lt;strong&gt;Update", delivery.html_body)

    def test_outbox_preserves_complete_html_document(self):
        original = "<!doctype html><html><body><strong>Update</strong></body></html>"
        delivery = queue_transactional_email(
            event_key="booking:23:updated",
            subject="Booking updated",
            plain_body="Plain update",
            html_body=original,
            recipients=["client@example.com"],
        )
        delivery.refresh_from_db()
        self.assertEqual(delivery.plain_body, "Plain update")
        self.assertEqual(delivery.html_body, original)

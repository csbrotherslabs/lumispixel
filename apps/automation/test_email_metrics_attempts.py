from django.test import TestCase
from django.utils import timezone
from apps.notifications.models import EmailDelivery, EmailAttempt, BrevoEmailEvent
from apps.notifications.brevo_webhook import digest
from .email_monitoring import email_snapshot, delivery_rows, filtered_rows

class EmailAttemptMetricsTests(TestCase):
    def setUp(self):
        self.row = EmailDelivery.objects.create(idempotency_key="d"*64,
            event_key="metrics", subject="test", plain_body="test",
            recipients=["a@example.com", "b@example.com"], status="sent", attempt_count=2)
        for number in (1, 2):
            EmailAttempt.objects.create(delivery=self.row, number=number,
                started_at=timezone.now(), transport="brevo",
                provider_message_id=f"<{number}@example.com>", outcome="sent")

    def event(self, recipient, event="delivered", number=2):
        BrevoEmailEvent.objects.create(delivery=self.row,
            fingerprint=digest(f"{recipient}:{event}:{number}"),
            recipient_hash=digest(recipient), event=event,
            provider_message_id=f"<{number}@example.com>", occurred_at=1700000000000)

    def test_partial_and_full_delivery(self):
        self.event("a@example.com")
        counts = email_snapshot(7)[0]
        self.assertEqual(counts["partial_delivery"], 1)
        self.assertEqual(counts["delivered"], 0)
        self.assertEqual(counts["delivery_evidence_rate"], 0)
        self.event("b@example.com")
        counts = email_snapshot(7)[0]
        self.assertEqual(counts["delivered"], 1)
        self.assertEqual(counts["partial_delivery"], 0)
        self.assertEqual(counts["delivery_evidence_rate"], 100)
        self.assertEqual(filtered_rows(delivery_rows(7), "delivered").count(), 1)

    def test_historical_attempt_excluded(self):
        self.event("a@example.com", number=1)
        self.event("b@example.com", number=1)
        self.event("a@example.com", "hard_bounce", number=1)
        counts = email_snapshot(7)[0]
        self.assertEqual(counts["delivered"], 0)
        self.assertEqual(counts["partial_delivery"], 0)
        self.assertEqual(counts["provider_failure"], 0)

    def test_soft_bounce_is_temporary(self):
        self.event("a@example.com", "soft_bounce")
        counts = email_snapshot(7)[0]
        self.assertEqual(counts["deferred"], 1)
        self.assertEqual(counts["provider_failure"], 0)

    def test_smtp_excluded_from_brevo_denominator(self):
        EmailDelivery.objects.create(idempotency_key="e"*64,
            event_key="smtp", subject="test", plain_body="test",
            recipients=["a@example.com"], status="sent", attempt_count=1)
        self.event("a@example.com")
        self.event("b@example.com")
        counts = email_snapshot(7)[0]
        self.assertEqual(counts["accepted"], 2)
        self.assertEqual(counts["brevo_accepted"], 1)
        self.assertEqual(counts["delivery_evidence_rate"], 100)

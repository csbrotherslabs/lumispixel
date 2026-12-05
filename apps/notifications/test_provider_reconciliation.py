from django.test import TestCase
from django.utils import timezone
from .models import EmailDelivery, EmailAttempt, BrevoEmailEvent
from .brevo_webhook import digest
from .provider_reconciliation import reconcile_provider_events


class ProviderReconciliationTests(TestCase):
    def setUp(self):
        self.delivery = EmailDelivery.objects.create(idempotency_key="a"*64,
            event_key="recovery", subject="test", plain_body="test",
            recipients=["a@example.com", "b@example.com"],
            status=EmailDelivery.Status.UNCERTAIN, attempt_count=1)
        self.attempt = EmailAttempt.objects.create(delivery=self.delivery,
            number=1, started_at=timezone.now(), transport="brevo",
            provider_message_id="<known@example.com>", outcome="uncertain")

    def evidence(self, recipient, event="delivered", message_id=None):
        return BrevoEmailEvent.objects.create(fingerprint=digest(recipient+event),
            provider_message_id=message_id or self.attempt.provider_message_id,
            recipient_hash=digest(recipient), event=event, occurred_at=1700000000000)

    def test_all_recipients_required_and_idempotent(self):
        self.evidence("a@example.com")
        self.assertEqual(reconcile_provider_events(), {"linked": 1, "recovered": 0})
        self.evidence("b@example.com", "request")
        self.assertEqual(reconcile_provider_events(), {"linked": 1, "recovered": 1})
        self.delivery.refresh_from_db()
        self.attempt.refresh_from_db()
        self.assertEqual(self.delivery.status, EmailDelivery.Status.SENT)
        self.assertEqual(self.attempt.outcome, "sent")
        self.assertEqual(reconcile_provider_events(), {"linked": 0, "recovered": 0})

    def test_wrong_recipient_and_bounce_do_not_recover(self):
        wrong = self.evidence("other@example.com")
        self.evidence("a@example.com")
        self.evidence("b@example.com", "hard_bounce")
        self.assertEqual(reconcile_provider_events()["recovered"], 0)
        wrong.refresh_from_db()
        self.assertIsNone(wrong.delivery_id)

    def test_historical_attempt_not_recovered(self):
        self.evidence("a@example.com")
        self.evidence("b@example.com")
        EmailDelivery.objects.filter(pk=self.delivery.pk).update(attempt_count=2)
        self.assertEqual(reconcile_provider_events()["recovered"], 0)

import smtplib
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from .email_delivery import MAX_DELIVERY_ATTEMPTS, deliver_email, queue_transactional_email, record_failure
from .models import EmailDelivery


class DeliveryReliabilityTests(TestCase):
    def make_delivery(self, event="p2:test"):
        return queue_transactional_email(event_key=event, subject="Test", plain_body="Body", recipients=["USER@example.com"])

    def test_idempotency_survives_repeated_queueing(self):
        first = self.make_delivery()
        second = self.make_delivery()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(EmailDelivery.objects.count(), 1)

    def test_421_is_transient_and_schedules_retry(self):
        delivery = self.make_delivery("p2:421")
        delivery.attempt_count = 1
        delivery.status = EmailDelivery.Status.SENDING
        delivery.save(update_fields=("attempt_count", "status"))
        record_failure(delivery.pk, smtplib.SMTPResponseException(421, b"provider unavailable"))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.Status.RETRY)
        self.assertEqual(delivery.failure_kind, EmailDelivery.FailureKind.TRANSIENT)
        self.assertIsNotNone(delivery.next_attempt_at)

    def test_550_is_permanent_and_dead_letters_immediately(self):
        delivery = self.make_delivery("p2:550")
        delivery.status = EmailDelivery.Status.SENDING
        delivery.attempt_count = 1
        delivery.save(update_fields=("status", "attempt_count"))
        record_failure(delivery.pk, smtplib.SMTPResponseException(550, b"mailbox unavailable"))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.Status.DEAD)
        self.assertEqual(delivery.failure_kind, EmailDelivery.FailureKind.PERMANENT)
        self.assertIsNotNone(delivery.dead_at)

    def test_retry_budget_exhaustion_dead_letters_poison_message(self):
        delivery = self.make_delivery("p2:poison")
        delivery.attempt_count = MAX_DELIVERY_ATTEMPTS
        delivery.status = EmailDelivery.Status.SENDING
        delivery.save(update_fields=("attempt_count", "status"))
        record_failure(delivery.pk, smtplib.SMTPDataError(451, b"temporary rejection"))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.Status.DEAD)

    def test_timeout_at_budget_remains_uncertain(self):
        delivery = self.make_delivery("p2:ambiguous")
        delivery.status = EmailDelivery.Status.SENDING
        delivery.attempt_count = MAX_DELIVERY_ATTEMPTS
        delivery.save(update_fields=("status", "attempt_count"))
        record_failure(delivery.pk, TimeoutError("provider timeout"))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.Status.UNCERTAIN)
        self.assertIsNone(delivery.next_attempt_at)

    @patch("apps.notifications.email_delivery.EmailMultiAlternatives.send", return_value=1)
    def test_sent_delivery_is_not_sent_twice(self, send):
        delivery = self.make_delivery("p2:duplicate")
        self.assertTrue(deliver_email(delivery.pk))
        self.assertFalse(deliver_email(delivery.pk))
        self.assertEqual(send.call_count, 1)

    @patch("apps.notifications.tasks.deliver_transactional_email.delay")
    def test_reconciliation_only_enqueues_due_retries(self, delay):
        from .tasks import reconcile_pending_transactional_emails
        due = self.make_delivery("p2:due")
        due.status = EmailDelivery.Status.RETRY
        due.next_attempt_at = timezone.now() - timedelta(seconds=1)
        due.save(update_fields=("status", "next_attempt_at"))
        future = self.make_delivery("p2:future")
        future.status = EmailDelivery.Status.RETRY
        future.next_attempt_at = timezone.now() + timedelta(hours=1)
        future.save(update_fields=("status", "next_attempt_at"))
        reconcile_pending_transactional_emails()
        delay.assert_called_once_with(due.pk)


    @patch("apps.notifications.tasks.deliver_transactional_email.delay")
    @patch("apps.notifications.email_delivery.EmailMultiAlternatives.send")
    def test_interrupted_claim_is_quarantined_not_resent(self, send, delay):
        from django.conf import settings
        from .models import EmailAttempt
        from .tasks import reconcile_pending_transactional_emails
        stale = self.make_delivery("p4:interrupted")
        fresh = self.make_delivery("p4:active")
        now = timezone.now()
        for row, started in ((stale, now - timedelta(seconds=max(3600, settings.CELERY_TASK_TIME_LIMIT + 300) + 60)), (fresh, now)):
            row.status = EmailDelivery.Status.SENDING
            row.attempt_count = 1
            row.last_attempt_at = started
            row.save(update_fields=["status", "attempt_count", "last_attempt_at"])
            EmailAttempt.objects.create(delivery=row, number=1, started_at=started, transport="smtp")
        reconcile_pending_transactional_emails()
        reconcile_pending_transactional_emails()
        stale.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(stale.status, EmailDelivery.Status.UNCERTAIN)
        self.assertEqual(stale.last_error, "WorkerOutcomeUnknown")
        self.assertIsNone(stale.next_attempt_at)
        self.assertEqual(fresh.status, EmailDelivery.Status.SENDING)
        attempt = EmailAttempt.objects.get(delivery=stale, number=1)
        self.assertEqual(attempt.outcome, "uncertain")
        self.assertIsNotNone(attempt.finished_at)
        self.assertFalse(deliver_email(stale.pk))
        delay.assert_not_called()
        send.assert_not_called()

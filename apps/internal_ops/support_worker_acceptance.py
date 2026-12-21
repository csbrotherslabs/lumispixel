"""Isolated broker/worker acceptance smoke test. Never uses live Redis or email."""
from unittest.mock import patch

from celery.contrib.testing.worker import start_worker
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase

from config.celery import app
from apps.automation.tasks import reconcile_support_notifications
from apps.internal_ops.models import SupportTicket, SupportNotificationEvent
from apps.internal_ops.support_notification_events import record_event
from apps.notifications.models import EmailDelivery


class SupportWorkerTests(TransactionTestCase):
    def test_worker_recovers_persisted_event_through_registered_task(self):
        self.assertEqual(settings.CELERY_BROKER_URL, "memory://")
        self.assertEqual(app.conf.broker_url, "memory://")
        self.assertEqual(app.conf.result_backend, "cache+memory://")
        self.assertFalse(app.conf.task_always_eager)
        self.assertEqual(settings.EMAIL_BACKEND, "django.core.mail.backends.locmem.EmailBackend")
        schedule = settings.CELERY_BEAT_SCHEDULE["reconcile-support-notifications"]
        self.assertEqual(schedule["task"], reconcile_support_notifications.name)
        self.assertEqual(schedule["schedule"], 60.0)
        User = get_user_model()
        owner = User.objects.create_user(email="hc6-worker@example.com", password="Worker-test-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        ticket = SupportTicket.objects.create(requester=owner, category="technical", subject="Worker test", description="Issue")
        event = record_event(ticket, "created")
        # Exercise the actual support worker but leave transport delivery to the
        # email subsystem's separate regression tests.
        with patch("apps.notifications.tasks.deliver_transactional_email.delay"):
            with start_worker(app, pool="solo", concurrency=1, perform_ping_check=False,
                              queues=["hc6-support-smoke"], shutdown_timeout=20):
                result = reconcile_support_notifications.apply_async(queue="hc6-support-smoke")
                self.assertEqual(result.get(timeout=30, disable_sync_subtasks=False), 1)
        event.refresh_from_db()
        self.assertEqual(event.status, SupportNotificationEvent.Status.QUEUED)
        self.assertEqual(event.attempts, 1)
        self.assertEqual(EmailDelivery.objects.filter(event_key=f"support.created.customer:{ticket.pk}").count(), 1)

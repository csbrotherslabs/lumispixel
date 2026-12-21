from datetime import timedelta
from unittest.mock import patch
import smtplib

from django.core.exceptions import ValidationError, PermissionDenied
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone

from apps.accounts.models import User
from apps.automation.email_recovery import resolve_email
from apps.automation.email_monitoring import email_snapshot
from apps.notifications.models import (EmailDelivery, EmailAttempt, BrevoEmailEvent,
    EmailRecipientSuppression, EmailRecoveryEvent)
from apps.notifications.brevo_webhook import persist_event, digest
from apps.notifications.email_delivery import deliver_email, record_failure
from apps.notifications.provider_lookup import recipient_outcomes
from apps.notifications.provider_reconciliation import reconcile_provider_events
from apps.notifications.recovery import requeue_dead
from apps.notifications.suppression import clear
from django.db import transaction


@override_settings(TRANSACTIONAL_EMAIL_TRANSPORT="smtp")
class IW12EmailEvidenceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email="iw12-email-admin@example.invalid",
            password="test-pass", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.now = timezone.now()
        self.delivery = self.new_delivery("a", status="uncertain", attempt_count=1)
        self.attempt = EmailAttempt.objects.create(delivery=self.delivery, number=1,
            started_at=self.now-timedelta(minutes=1), transport="brevo",
            provider_message_id="known-message", outcome="uncertain")

    def new_delivery(self, letter, **kwargs):
        return EmailDelivery.objects.create(idempotency_key=letter*64, event_key="test:"+letter,
            subject="Test", plain_body="Body", recipients=["a@example.invalid"], **kwargs)

    def event(self, kind, recipient="a@example.invalid", message="known-message", stamp=None):
        with transaction.atomic():
            persist_event((kind, recipient, message, stamp or int(self.now.timestamp()*1000),
                           self.delivery.idempotency_key, 1))

    @patch("apps.notifications.email_delivery.EmailMultiAlternatives.send")
    def test_verified_hard_bounce_blocks_future_dispatch(self, send):
        self.event("hard_bounce")
        self.event("hard_bounce")
        self.assertEqual(EmailRecipientSuppression.objects.count(), 1)
        row = self.new_delivery("b")
        self.assertFalse(deliver_email(row.pk))
        row.refresh_from_db()
        self.assertEqual((row.status, row.last_error, row.attempt_count), ("dead", "RecipientSuppressed", 0))
        self.assertEqual(row.recipients, ["a@example.invalid"])
        send.assert_not_called()

    def test_temporary_unmatched_and_old_evidence_not_suppressed(self):
        self.event("soft_bounce")
        self.event("unsubscribed")
        self.event("hard_bounce", recipient="other@example.invalid")
        self.event("invalid_email", stamp=int((self.now-timedelta(days=1)).timestamp()*1000))
        self.assertFalse(EmailRecipientSuppression.objects.exists())

    def test_clear_is_audited_and_replay_does_not_reactivate(self):
        self.event("spam")
        row = clear(recipient_hash=digest("a@example.invalid"), user=self.admin, reason="Verified remediation")
        self.assertFalse(row.active)
        self.event("spam")
        row.refresh_from_db()
        self.assertFalse(row.active)
        from apps.internal_ops.models import InternalAuditEvent
        self.assertTrue(InternalAuditEvent.objects.filter(action="automation.email.suppression.clear").exists())

    def test_current_attempt_report_matches_reference(self):
        from apps.automation.email_monitoring import _orm_counts

        self.event("delivered")
        self.event("soft_bounce")
        self.event("spam")
        self.event("hard_bounce")
        self.new_delivery("b", status="sent")
        self.new_delivery("c", status="failed")
        self.new_delivery("d", status="retry")
        now = timezone.now()
        reference = _orm_counts(7, now)
        reference.pop("accepted_delivered")
        counts, events, types, backlog = email_snapshot(7, now)
        self.assertEqual(counts.pop("delivery_evidence_rate"), 100.0)
        self.assertEqual(counts, reference)
        self.assertEqual(events, {"total": 4, "unmatched": 0})
        self.assertEqual(sum(row["total"] for row in types), 4)
        self.assertEqual(backlog["dead"], 1)

    def test_message_id_collision_cannot_resolve_or_suppress(self):
        other = self.new_delivery("b", status="uncertain", attempt_count=1)
        EmailAttempt.objects.create(delivery=other, number=1, started_at=self.now,
            transport="brevo", provider_message_id="known-message")
        self.event("delivered")
        self.event("hard_bounce")
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, "uncertain")
        self.assertFalse(EmailRecipientSuppression.objects.exists())
        self.assertEqual(set(recipient_outcomes(self.attempt).values()), {"unknown"})
        self.assertEqual(email_snapshot(7)[0]["delivered"], 0)

    def test_multi_recipient_partial_evidence_does_not_resolve(self):
        self.delivery.recipients = ["a@example.invalid", "b@example.invalid"]
        self.delivery.save(update_fields=["recipients"])
        self.event("delivered")
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, "uncertain")
        self.assertCountEqual(recipient_outcomes(self.attempt).values(), ["delivered", "unknown"])
        self.event("request", recipient="b@example.invalid")
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, "sent")
        self.assertCountEqual(recipient_outcomes(self.attempt).values(), ["delivered", "accepted"])

    def test_cursor_prevents_unresolved_head_starvation(self):
        other = self.new_delivery("b", status="uncertain", attempt_count=1)
        EmailAttempt.objects.create(delivery=other, number=1, started_at=self.now,
            transport="brevo", provider_message_id="second")
        BrevoEmailEvent.objects.create(delivery=other, fingerprint="e"*64, event="delivered",
            recipient_hash=digest("a@example.invalid"), provider_message_id="second",
            occurred_at=int(self.now.timestamp()*1000))
        self.assertEqual(reconcile_provider_events(limit=1)["recovered"], 0)
        self.assertEqual(reconcile_provider_events(limit=1)["recovered"], 1)
        other.refresh_from_db()
        self.assertEqual(other.status, "sent")

    def test_verified_failure_manual_retry_once(self):
        row = self.new_delivery("b", status="sending", attempt_count=6)
        EmailAttempt.objects.create(delivery=row, number=6, started_at=self.now)
        record_failure(row.pk, smtplib.SMTPDataError(451,b"transient"))
        row = requeue_dead(delivery_id=row.pk, user=self.admin, reason="Verified remediation")
        self.assertEqual((row.status, row.attempt_limit), ("pending", 7))
        EmailDelivery.objects.filter(pk=row.pk).update(status="dead")
        with self.assertRaises(ValidationError):
            requeue_dead(delivery_id=row.pk, user=self.admin, reason="Repeated")
        self.assertEqual(EmailRecoveryEvent.objects.filter(delivery=row).count(), 1)

    def test_manual_non_acceptance_rejects_conflicting_provider_evidence(self):
        with self.assertRaises(ValidationError):
            resolve_email(delivery_id=self.delivery.pk, user=self.admin, outcome="not_accepted", evidence="Claim")
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, "uncertain")

    def test_manual_resolution_updates_current_attempt_without_resend(self):
        resolve_email(delivery_id=self.delivery.pk, user=self.admin, outcome="accepted", evidence="Verified provider reference")
        self.attempt.refresh_from_db()
        self.delivery.refresh_from_db()
        self.assertEqual((self.delivery.status, self.attempt.outcome), ("sent", "manual_accepted"))
        self.assertIsNotNone(self.attempt.finished_at)
        self.assertFalse(deliver_email(self.delivery.pk))

    @patch("apps.notifications.email_delivery.EmailMultiAlternatives.send", return_value=1)
    def test_smtp_multiple_recipients_remain_uncertain(self, send):
        row = self.new_delivery("b")
        row.recipients = ["a@example.invalid", "b@example.invalid"]
        row.save(update_fields=["recipients"])
        with self.assertRaises(RuntimeError):
            deliver_email(row.pk)
        row.refresh_from_db()
        self.assertEqual((row.status, row.failure_kind), ("uncertain", "unknown"))
        self.assertFalse(deliver_email(row.pk))
        send.assert_called_once()

    @patch("apps.notifications.email_delivery.EmailMultiAlternatives.send", side_effect=TimeoutError())
    def test_ambiguous_timeout_not_recoverable(self, send):
        row = self.new_delivery("b")
        with self.assertRaises(TimeoutError):
            deliver_email(row.pk)
        row.refresh_from_db()
        self.assertEqual((row.status, row.failure_kind), ("uncertain", "unknown"))
        with self.assertRaises(ValidationError):
            requeue_dead(delivery_id=row.pk, user=self.admin, reason="Unsafe")


    def test_failure_before_message_binding_is_applied_on_binding(self):
        self.attempt.provider_message_id = ""
        self.attempt.save(update_fields=["provider_message_id"])
        self.event("hard_bounce")
        self.assertFalse(EmailRecipientSuppression.objects.exists())
        self.event("request")
        self.assertTrue(EmailRecipientSuppression.objects.filter(recipient_hash=digest("a@example.invalid"), active=True).exists())


    def test_recovery_blocks_recorded_provider_identity_without_callback(self):
        row = self.new_delivery("b", status="dead", attempt_count=1,
                                failure_kind="permanent", last_error="ProviderRejected")
        EmailAttempt.objects.create(delivery=row, number=1, started_at=self.now,
            finished_at=self.now, transport="brevo", outcome="dead",
            provider_message_id="recorded-provider-id")
        self.assertFalse(row.brevo_events.exists())
        with self.assertRaises(ValidationError):
            requeue_dead(delivery_id=row.pk, user=self.admin, reason="Investigated")
        row.refresh_from_db()
        self.assertEqual(row.status, "dead")
        self.assertFalse(EmailRecoveryEvent.objects.filter(delivery=row).exists())


class ProviderBindingRaceTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_one_owner_for_simultaneous_callbacks(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections

        now = timezone.now()
        keys = ["a" * 64, "b" * 64]
        for key in keys:
            delivery = EmailDelivery.objects.create(
                idempotency_key=key, event_key="race:" + key, subject="Synthetic",
                plain_body="", recipients=["race@example.invalid"], status="uncertain", attempt_count=1,
            )
            EmailAttempt.objects.create(delivery=delivery, number=1, started_at=now, transport="brevo")

        ready = Barrier(2, timeout=10)

        def callback(key):
            try:
                with transaction.atomic():
                    EmailDelivery.objects.select_for_update().get(idempotency_key=key)
                    ready.wait()
                    persist_event(("delivered", "race@example.invalid", "shared-id",
                                   int(now.timestamp() * 1000), key, 1))
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(callback, keys))

        owner = EmailAttempt.objects.get(provider_message_id="shared-id")
        self.assertEqual(BrevoEmailEvent.objects.get(provider_message_id="shared-id").delivery_id, owner.delivery_id)
        self.assertEqual(owner.delivery.status, "sent")
        other = EmailAttempt.objects.filter(delivery__idempotency_key__in=keys).exclude(pk=owner.pk).get()
        self.assertEqual((other.provider_message_id, other.delivery.status), ("", "uncertain"))

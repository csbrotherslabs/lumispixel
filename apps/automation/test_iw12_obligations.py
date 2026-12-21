from datetime import timedelta
from uuid import UUID
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.automation import registry, services
from apps.automation.exceptions import reconcile, refresh, transition
from apps.automation.failure_policy import PermanentExecutionError
from apps.automation.models import AutomationJob, OperationalException, ExceptionScanCursor
from apps.automation.test_iw12_execution import owner
from apps.internal_ops.models import InternalAuditEvent
from apps.notifications.models import EmailIntent, EmailDelivery
from apps.notifications.intents import cancel_missing_intent
from apps.workflows.models import AutomationExecution, AutomationRule, WorkflowAttempt
from apps.workflows.recovery import retry_failed


class ObligationTests(TestCase):
    def setUp(self):
        self.studio = owner("iw12-obligations@example.invalid")
        self.admin = User.objects.create_superuser(email="iw12-exception-admin@example.invalid",
            password="test-pass", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.job = AutomationJob.objects.create(photographer=self.studio, kind="test", event_key="test",
            target_id=1, status="failed", attempts=5, max_attempts=5)

    def test_reconcile_idempotent_and_preserves_acknowledgement(self):
        reconcile()
        row = OperationalException.objects.get(source="platform", source_id=self.job.pk)
        transition(exception_id=row.pk, user=self.admin, action="acknowledge", reason="Investigating")
        reconcile()
        row.refresh_from_db()
        self.assertEqual(row.status, "acknowledged")
        self.assertEqual(OperationalException.objects.filter(source="platform", source_id=self.job.pk).count(), 1)
        self.assertTrue(InternalAuditEvent.objects.filter(action="automation.exception.acknowledge").exists())

    def test_retry_pending_not_resolution_and_reopens(self):
        row = refresh("platform", self.job.pk)
        AutomationJob.objects.filter(pk=self.job.pk).update(status="retry", available_at=timezone.now(), max_attempts=10)
        row = refresh("platform", self.job.pk)
        self.assertEqual((row.status, row.evidence), ("open", "pending"))
        AutomationJob.objects.filter(pk=self.job.pk).update(status="succeeded")
        row = refresh("platform", self.job.pk)
        self.assertEqual((row.status, row.evidence), ("resolved", "execution_committed"))
        AutomationJob.objects.filter(pk=self.job.pk).update(status="failed")
        self.assertEqual(refresh("platform", self.job.pk).status, "open")

    def test_missing_source_does_not_clear_and_unverified_resolution_denied(self):
        row = refresh("platform", self.job.pk)
        with self.assertRaises(ValidationError):
            transition(exception_id=row.pk, user=self.admin, action="resolve", reason="No proof")
        self.job.delete()
        row = refresh("platform", row.source_id)
        self.assertEqual((row.status, row.evidence), ("open", "unavailable"))

    def test_bounded_cursor_reaches_new_records(self):
        other = AutomationJob.objects.create(photographer=self.studio, kind="test", event_key="other",
            target_id=2, status="failed")
        reconcile(limit=1)
        self.assertTrue(OperationalException.objects.filter(source="platform", source_id=self.job.pk).exists())
        reconcile(limit=1)
        self.assertTrue(OperationalException.objects.filter(source="platform", source_id=other.pk).exists())
        self.assertEqual(ExceptionScanCursor.objects.get(source="platform").last_pk, str(other.pk))

    def test_intent_creation_is_not_transport_acceptance(self):
        intent = EmailIntent.objects.create(key="a"*64, event_key="secure", kind="account.verify")
        EmailIntent.objects.filter(pk=intent.pk).update(created_at=timezone.now()-timedelta(hours=1))
        row = refresh("email_intent", intent.pk)
        self.assertEqual(row.code, "missing_email_intent_delivery")
        delivery = EmailDelivery.objects.create(idempotency_key="b"*64, event_key="secure", subject="private",
            plain_body="private", recipients=["private@example.invalid"], status="uncertain")
        EmailIntent.objects.filter(pk=intent.pk).update(delivery=delivery)
        self.assertEqual(refresh("email_intent", intent.pk).evidence, "outbox_recorded")
        self.assertEqual(refresh("email_delivery", delivery.pk).code, "submission_uncertain")
        delivery.status = "sent"
        delivery.save(update_fields=["status"])
        self.assertEqual(refresh("email_delivery", delivery.pk).evidence, "transport_accepted")

    def test_cancel_intent_audited(self):
        intent = EmailIntent.objects.create(key="c"*64, event_key="cancel", kind="account.verify")
        EmailIntent.objects.filter(pk=intent.pk).update(created_at=timezone.now()-timedelta(hours=1))
        refresh("email_intent", intent.pk)
        cancel_missing_intent(intent_id=intent.pk, user=self.admin, reason="Verified cancellation")
        row = refresh("email_intent", intent.pk)
        self.assertEqual((row.status, row.evidence), ("resolved", "obligation_cancelled"))
        self.assertTrue(InternalAuditEvent.objects.filter(action="automation.email.intent.cancel").exists())

    def test_permanent_failure_is_not_replayed(self):
        def handler(**kwargs):
            raise PermanentExecutionError("private")
        with patch.dict(registry._registry, {"permanent": registry.Definition(handler)}):
            job = services.enqueue(photographer_id=self.studio.pk, kind="permanent", event_key="event", target_id=1)
            self.assertEqual(services.execute(job.pk), "failed")
            self.assertEqual(services.execute(job.pk), "failed")
            job.refresh_from_db()
            self.assertEqual(job.attempts, 1)
            row = refresh("platform", job.pk)
            with self.assertRaises(ValidationError):
                transition(exception_id=row.pk, user=self.admin, action="retry", reason="Not eligible")

    def test_retry_authorized_platform_via_exception(self):
        row = refresh("platform", self.job.pk)
        with patch.dict(registry._registry, {"test": registry.Definition(lambda **kwargs: None)}):
            transition(exception_id=row.pk, user=self.admin, action="retry", reason="Verified")
        self.job.refresh_from_db()
        row.refresh_from_db()
        self.assertEqual((self.job.status, row.status, row.evidence), ("retry", "open", "pending"))

    def test_workflow_recovery_requires_proven_attempt_and_single_cycle(self):
        rule = AutomationRule.objects.create(photographer=self.studio, name="Test",
            trigger=AutomationRule.Trigger.BOOKING_CONFIRMED, action=AutomationRule.Action.SEND_CONTRACT, enabled=True)
        row = AutomationExecution.objects.create(rule=rule, photographer=self.studio, event_key="test",
            trigger=rule.trigger, target_type="clients.clientsession", target_id=1, status="failed", attempts=6)
        with self.assertRaises(ValidationError):
            retry_failed(row.pk, self.admin, "Legacy")
        now = timezone.now()
        WorkflowAttempt.objects.create(execution=row, number=6, started_at=now, finished_at=now, outcome="failed")
        retry_failed(row.pk, self.admin, "Verified")
        row.refresh_from_db()
        self.assertEqual((row.status, row.max_attempts), ("retry", 12))
        AutomationExecution.objects.filter(pk=row.pk).update(status="failed")
        with self.assertRaises(ValidationError):
            retry_failed(row.pk, self.admin, "Again")

    def test_endpoint_authorization_and_csrf(self):
        row = refresh("platform", self.job.pk)
        directory = reverse("internal_ops:automation_exception_directory")
        action = reverse("internal_ops:automation_exception_action", args=[row.pk])
        self.client.force_login(self.studio.user)
        self.assertEqual(self.client.get(directory).status_code, 403)
        self.assertEqual(self.client.post(action, {"action":"acknowledge", "reason":"Unauthorized"}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(directory).json()["results"][0]["id"], row.pk)
        self.assertEqual(self.client.get(action).status_code, 405)
        self.assertEqual(self.client.post(action, {"action":"assign", "reason":"Owner", "assignee_id":self.admin.pk}).status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.assigned_to_id, self.admin.pk)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin)
        self.assertEqual(csrf.post(action, {"action":"acknowledge", "reason":"Missing CSRF"}).status_code, 403)
        User.objects.filter(pk=self.admin.pk).update(is_superuser=False, is_active=False)
        with self.assertRaises(PermissionDenied):
            transition(exception_id=row.pk, user=self.admin, action="acknowledge", reason="Revoked")

    @override_settings(EMAIL_RECONCILIATION_START="")
    def test_disabled_business_cohort_unavailable(self):
        row = OperationalException.objects.create(source="business.invoice_issue", source_id=1,
                                                   code="missing_business_email")
        self.assertEqual(refresh(row.source, row.source_id).evidence, "unavailable")


    def test_business_cutover_and_outbox_evidence(self):
        now = timezone.now()
        user = User.objects.create_user(email="iw12-awaiting@example.invalid", password="test-pass",
            account_status="pending_email_verification", email_verified=False)
        User.objects.filter(pk=user.pk).update(date_joined=now-timedelta(hours=1))
        with self.settings(EMAIL_RECONCILIATION_START=(now-timedelta(days=1)).isoformat()):
            row = refresh("business.account_verification", user.pk)
            self.assertEqual(row.code, "missing_business_email")
            self.assertEqual(row.source_id, str(user.pk))
            self.assertEqual(refresh("business.account_verification", user.pk.hex).pk, row.pk)
            from uuid import uuid4
            EmailDelivery.objects.create(idempotency_key="c"*64,
                event_key=f"account.verify:{uuid4()}:synthetic",
                subject="Synthetic", plain_body="", recipients=["synthetic@example.invalid"])
            self.assertEqual(refresh("business.account_verification", user.pk).code, "missing_business_email")
            EmailDelivery.objects.create(idempotency_key="d"*64, event_key=f"account.verify:{user.pk}:synthetic",
                subject="Synthetic", plain_body="", recipients=["synthetic@example.invalid"])
            row = refresh("business.account_verification", user.pk)
            self.assertEqual((row.status, row.evidence), ("resolved", "outbox_recorded"))

    def test_resolution_rechecks_and_audits_once(self):
        row = refresh("platform", self.job.pk)
        AutomationJob.objects.filter(pk=self.job.pk).update(status="succeeded")
        row = transition(exception_id=row.pk, user=self.admin, action="resolve", reason="Verified committed state")
        self.assertEqual(row.status, "resolved")
        with self.assertRaises(ValidationError):
            transition(exception_id=row.pk, user=self.admin, action="resolve", reason="Repeated")
        self.assertEqual(InternalAuditEvent.objects.filter(action="automation.exception.resolve").count(), 1)


    def test_uuid_cursor_preserves_native_order_and_wraps(self):
        now = timezone.now()
        keys = [UUID("80000000-0000-4000-8000-000000000001"),
                UUID("f0000000-0000-4000-8000-000000000002")]
        for i, key in enumerate(keys):
            user = User.objects.create_user(id=key, email=f"iw12-uuid-{i}@example.invalid",
                password="test-pass", account_status="pending_email_verification", email_verified=False)
            User.objects.filter(pk=user.pk).update(date_joined=now-timedelta(hours=1))
        source = "business.account_verification"
        with self.settings(EMAIL_RECONCILIATION_START=(now-timedelta(days=1)).isoformat()):
            reconcile(limit=1)
            self.assertEqual(ExceptionScanCursor.objects.get(source=source).last_pk, str(keys[0]))
            reconcile(limit=1)
            self.assertEqual(ExceptionScanCursor.objects.get(source=source).last_pk, str(keys[1]))
            reconcile(limit=1)
            self.assertEqual(ExceptionScanCursor.objects.get(source=source).last_pk, "")
            reconcile(limit=1)
            self.assertEqual(set(OperationalException.objects.filter(source=source).values_list("source_id", flat=True)),
                             {str(key) for key in keys})

    def test_assignment_validates_uuid_and_active_superuser(self):
        row = refresh("platform", self.job.pk)
        url = reverse("internal_ops:automation_exception_action", args=[row.pk])
        self.client.force_login(self.admin)
        for invalid in ("not-a-uuid", "123", str(self.studio.user_id), "ffffffff-ffff-ffff-ffff-ffffffffffff"):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.post(url, {"action": "assign", "reason": "Test",
                                                       "assignee_id": invalid}).status_code, 400)
        row.refresh_from_db()
        self.assertIsNone(row.assigned_to_id)
        transition(exception_id=row.pk, user=self.admin, action="assign", reason="Verified", assignee_id=self.admin.pk)
        row.refresh_from_db()
        self.assertEqual(row.assigned_to_id, self.admin.pk)


class ReconciliationPublicationTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_first_publication_keeps_newest_start(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        from apps.automation.models import OperationalReconciliationState
        from apps.automation.reconciliation_health import record

        ready = Barrier(2, timeout=10)
        newest = timezone.now() - timedelta(seconds=5)

        def publish(data):
            try:
                ready.wait()
                record("exceptions", *data)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(publish, [(newest - timedelta(seconds=1), "completed"), (newest, "failed")]))

        row = OperationalReconciliationState.objects.get(key="exceptions")
        self.assertEqual((row.started_at, row.outcome), (newest, "failed"))

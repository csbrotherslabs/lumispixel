from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.core.exceptions import ValidationError, PermissionDenied
from django.db import connections, close_old_connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.automation import registry, services
from apps.automation.execution_contracts import ExecutionState, operational_state
from apps.automation.models import AutomationJob, AutomationAttempt
from apps.automation.recovery import retry_failed
from apps.workflows import execution as workflow
from apps.workflows.models import AutomationExecution, AutomationRule, WorkflowAttempt


def owner(email):
    user = User.objects.create_user(email=email, password="test-pass",
        primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status=User.AccountStatus.ACTIVE,
        email_verified=True)
    return PhotographerProfile.objects.create(user=user, slug=email.split("@")[0], onboarding_completed=True)


class ExecutionFoundationTests(TestCase):
    def setUp(self):
        self.owner = owner("iw12-owner@example.invalid")
        self.other = owner("iw12-other@example.invalid")
        self.kind = "iw12.test"

    def job(self, handler, budget=2):
        with patch.dict(registry._registry, {self.kind: registry.Definition(handler, budget)}):
            return services.enqueue(photographer_id=self.owner.pk, kind=self.kind, event_key="event", target_id=1)

    def workflow(self, **kwargs):
        rule = AutomationRule.objects.create(photographer=self.owner, name="Test",
            trigger=AutomationRule.Trigger.BOOKING_CONFIRMED, action=AutomationRule.Action.SEND_CONTRACT,
            enabled=True)
        return AutomationExecution.objects.create(rule=rule, photographer=self.owner,
            event_key="test", trigger=rule.trigger, target_type="clients.clientsession", target_id=1, **kwargs)

    def test_platform_claim_and_fence(self):
        calls = []
        def handler(**kwargs):
            calls.append(kwargs)
        job = self.job(handler)
        with patch.dict(registry._registry, {self.kind: registry.Definition(handler, 2)}):
            number, status = services.claim(job.pk)
            self.assertEqual(status, "running")
            self.assertIsNone(services.claim(job.pk)[0])
            self.assertIsNone(job.history.get(number=number).finished_at)
            self.assertEqual(services.execute_claim(job.pk, number + 1), "running")
            self.assertEqual(services.execute_claim(job.pk, number), "succeeded")
            self.assertEqual(services.execute(job.pk), "succeeded")
        self.assertEqual(len(calls), 1)
        self.assertEqual(job.history.get().outcome, "succeeded")

    def test_failed_handler_rolls_back_and_budget_is_bounded(self):
        def handler(**kwargs):
            PhotographerProfile.objects.filter(pk=self.owner.pk).update(business_name="rolled-back")
            raise ValueError("private content")
        job = self.job(handler)
        with patch.dict(registry._registry, {self.kind: registry.Definition(handler, 2)}):
            self.assertEqual(services.execute(job.pk), "retry")
            self.assertEqual(services.execute(job.pk), "retry")
            AutomationJob.objects.filter(pk=job.pk).update(available_at=timezone.now()-timedelta(seconds=1))
            self.assertEqual(services.execute(job.pk), "failed")
            self.assertEqual(services.execute(job.pk), "failed")
        self.owner.refresh_from_db()
        self.assertNotEqual(self.owner.business_name, "rolled-back")
        self.assertEqual(list(job.history.order_by("number").values_list("error_code", flat=True)), ["ValueError", "ValueError"])

    def test_stale_claim_is_recorded_and_old_worker_fenced(self):
        job = self.job(lambda **kwargs: None)
        number, _ = services.claim(job.pk)
        AutomationJob.objects.filter(pk=job.pk).update(claimed_at=timezone.now()-timedelta(days=1))
        self.assertEqual(services.recover_stale_claims(), 1)
        self.assertEqual(job.history.get(number=number).outcome, "interrupted")
        self.assertEqual(services.execute_claim(job.pk, number), "retry")
        AutomationJob.objects.filter(pk=job.pk).update(available_at=timezone.now()-timedelta(seconds=1))
        with patch.dict(registry._registry, {self.kind: registry.Definition(lambda **kwargs: None, 2)}):
            self.assertEqual(services.execute(job.pk), "succeeded")
        self.assertEqual(job.history.count(), 2)

    def test_identity_collision_and_rollback(self):
        with patch.dict(registry._registry, {self.kind: registry.Definition(lambda **kwargs: None)}):
            job = services.enqueue(photographer_id=self.owner.pk, kind=self.kind, event_key="same", target_id=1)
            self.assertEqual(job.pk, services.enqueue(photographer_id=self.owner.pk, kind=self.kind, event_key="same", target_id=1).pk)
            with self.assertRaises(ValueError):
                services.enqueue(photographer_id=self.owner.pk, kind=self.kind, event_key="same", target_id=2)
            other = services.enqueue(photographer_id=self.other.pk, kind=self.kind, event_key="same", target_id=1)
            self.assertNotEqual(job.pk, other.pk)

    def test_workflow_durable_failure_and_terminal_fence(self):
        from apps.workflows.tasks import execute_automation
        row = self.workflow(max_attempts=2)
        with patch("apps.workflows.tasks.run_execution", side_effect=ValueError("private")) as handler:
            self.assertEqual(execute_automation(row.pk), "retry")
            self.assertEqual(execute_automation(row.pk), "retry")
            AutomationExecution.objects.filter(pk=row.pk).update(available_at=timezone.now()-timedelta(seconds=1))
            self.assertEqual(execute_automation(row.pk), "failed")
            self.assertEqual(execute_automation(row.pk), "failed")
            self.assertEqual(handler.call_count, 2)
        self.assertEqual(row.attempt_history.count(), 2)

    def test_workflow_stale_and_legacy_quarantine(self):
        row = self.workflow()
        number, _ = workflow.claim(row.pk)
        stale = timezone.now()-timedelta(days=1)
        AutomationExecution.objects.filter(pk=row.pk).update(started_at=stale)
        legacy = AutomationExecution.objects.create(rule=row.rule, photographer=self.owner,
            event_key="legacy", trigger=row.trigger, target_type=row.target_type, target_id=2,
            status="running", started_at=stale)
        self.assertEqual(workflow.recover_stale(), 2)
        self.assertEqual(row.attempt_history.get().outcome, "interrupted")
        self.assertEqual(workflow.execute_claim(row.pk, number, lambda _: (True, "")), "retry")
        legacy.refresh_from_db()
        self.assertEqual(operational_state("workflow", legacy.status, legacy.error), ExecutionState.UNCERTAIN)
        self.assertIsNone(workflow.claim(legacy.pk)[0])

    def test_manual_recovery_budget_and_fresh_authorization(self):
        job = self.job(lambda **kwargs: None, budget=1)
        AutomationJob.objects.filter(pk=job.pk).update(status="failed", attempts=1)
        admin = User.objects.create_superuser(email="iw12-admin@example.invalid", password="test-pass",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        with patch.dict(registry._registry, {self.kind: registry.Definition(lambda **kwargs: None, 1)}):
            retry_failed(job_id=job.pk, user=admin, reason="Verified")
            AutomationJob.objects.filter(pk=job.pk).update(status="failed", attempts=2)
            with self.assertRaises(ValidationError):
                retry_failed(job_id=job.pk, user=admin, reason="Again")
            User.objects.filter(pk=admin.pk).update(is_superuser=False, is_active=False)
            with self.assertRaises(PermissionDenied):
                retry_failed(job_id=job.pk, user=admin, reason="Revoked")


    def test_iw16_platform_ambiguous_claim_is_quarantined_without_blocking_scan(self):
        from apps.automation.exceptions import refresh, transition
        from apps.automation.execution_contracts import OUTCOME_UNKNOWN
        stale = timezone.now()-timedelta(days=2)
        broken = AutomationJob.objects.create(photographer=self.owner, kind=self.kind,
            event_key="broken", target_id=1, status="running", attempts=1, claimed_at=stale)
        good = self.job(lambda **kwargs: None)
        number, _ = services.claim(good.pk)
        AutomationJob.objects.filter(pk=good.pk).update(claimed_at=stale+timedelta(hours=1))
        self.assertEqual(services.recover_stale_claims(), 2)
        self.assertEqual(services.recover_stale_claims(), 0)
        broken.refresh_from_db()
        good.refresh_from_db()
        self.assertEqual((broken.status, broken.error_code, broken.attempts), ("failed", OUTCOME_UNKNOWN, 1))
        self.assertFalse(broken.history.exists())
        self.assertEqual(good.status, "retry")
        self.assertEqual(good.history.get(number=number).outcome, "interrupted")
        self.assertEqual(operational_state("platform", broken.status, broken.error_code), ExecutionState.UNCERTAIN)
        self.assertEqual(services.execute_claim(broken.pk, 1), "failed")
        admin = User.objects.create_superuser(email="iw16d-recovery@example.invalid")
        finding = refresh("platform", broken.pk)
        self.assertEqual((finding.code, finding.evidence), ("execution_uncertain", "observed"))
        with patch.dict(registry._registry, {self.kind: registry.Definition(lambda **kwargs: None, 2)}):
            with self.assertRaises(ValidationError):
                retry_failed(job_id=broken.pk, user=admin, reason="Do not replay")
            with self.assertRaises(ValidationError):
                transition(exception_id=finding.pk, user=admin, action="retry", reason="Do not replay")

    def test_iw16_direct_execution_rejects_inconsistent_attempt_before_handler(self):
        from apps.automation.execution_contracts import OUTCOME_UNKNOWN
        from unittest.mock import Mock
        handler = Mock()
        job = self.job(handler)
        number, _ = services.claim(job.pk)
        job.history.filter(number=number).update(outcome="failed")
        with patch.dict(registry._registry, {self.kind: registry.Definition(handler, 2)}):
            self.assertEqual(services.execute_claim(job.pk, number), "failed")
        handler.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.error_code, OUTCOME_UNKNOWN)
        self.assertEqual(job.history.get().outcome, "failed")

        row = self.workflow()
        number, _ = workflow.claim(row.pk)
        row.attempt_history.filter(number=number).update(outcome="failed")
        self.assertEqual(workflow.execute_claim(row.pk, number, handler), "failed")
        handler.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.error, OUTCOME_UNKNOWN)
        self.assertEqual(row.attempt_history.get().outcome, "failed")

    def test_iw16_missing_claim_timestamp_is_not_replayed(self):
        from apps.automation.execution_contracts import OUTCOME_UNKNOWN
        job = self.job(lambda **kwargs: None)
        services.claim(job.pk)
        AutomationJob.objects.filter(pk=job.pk).update(claimed_at=None)
        row = self.workflow()
        workflow.claim(row.pk)
        AutomationExecution.objects.filter(pk=row.pk).update(started_at=None)
        self.assertEqual(services.recover_stale_claims(), 1)
        self.assertEqual(workflow.recover_stale(), 1)
        job.refresh_from_db()
        row.refresh_from_db()
        self.assertEqual((job.status, job.error_code), ("failed", OUTCOME_UNKNOWN))
        self.assertEqual((row.status, row.error), ("failed", OUTCOME_UNKNOWN))
        self.assertIsNone(job.history.get().finished_at)
        self.assertIsNone(row.attempt_history.get().finished_at)

    def test_iw16_broker_outage_leaves_due_work_for_followup_scan(self):
        from apps.automation.tasks import scan_due_jobs
        from apps.workflows.tasks import reconcile_workflow_dispatch
        job = self.job(lambda **kwargs: None)
        row = self.workflow(status="queued")
        AutomationExecution.objects.filter(pk=row.pk).update(queued_at=timezone.now()-timedelta(hours=1))
        for task, target, pk in (
            (scan_due_jobs, "apps.automation.tasks.execute_job.delay", job.pk),
            (reconcile_workflow_dispatch, "apps.workflows.tasks.execute_automation.delay", row.pk),
        ):
            with patch(target, side_effect=RuntimeError("synthetic broker unavailable")) as dispatch:
                task()
                dispatch.assert_called_once_with(pk)
            with patch(target) as dispatch:
                task()
                dispatch.assert_called_once_with(pk)
        job.refresh_from_db()
        row.refresh_from_db()
        self.assertEqual((job.status, job.attempts), ("pending", 0))
        self.assertEqual((row.status, row.attempts), ("queued", 0))
        self.assertFalse(job.history.exists())
        self.assertFalse(row.attempt_history.exists())

    def test_iw16_conflicting_unfinished_attempts_fail_closed_in_both_engines(self):
        from apps.automation.execution_contracts import OUTCOME_UNKNOWN, stale_claim_age
        from unittest.mock import Mock
        handler = Mock()
        stale = timezone.now() - stale_claim_age() - timedelta(seconds=1)
        for recovery in (False, True):
            with self.subTest(recovery=recovery):
                # Synthetic corrupted evidence: a matching current claim and
                # a second unfinished attempt. Preserve both, never replay.
                job = AutomationJob.objects.create(photographer=self.owner, kind=self.kind,
                    event_key=f"conflict-{recovery}", target_id=1, status="running", attempts=2,
                    claimed_at=stale)
                row = AutomationExecution.objects.create(
                    rule=AutomationRule.objects.get_or_create(photographer=self.owner,
                        name="Conflict", trigger=AutomationRule.Trigger.BOOKING_CONFIRMED,
                        action=AutomationRule.Action.SEND_CONTRACT, defaults={"enabled": True})[0],
                    photographer=self.owner, event_key=f"conflict-{recovery}",
                    trigger=AutomationRule.Trigger.BOOKING_CONFIRMED, target_type="clients.clientsession",
                    target_id=1, status="running", attempts=2, started_at=stale)
                for number in (1, 2):
                    AutomationAttempt.objects.create(job=job, number=number, started_at=stale, outcome="running")
                    WorkflowAttempt.objects.create(execution=row, number=number, started_at=stale, outcome="running")
                with patch.dict(registry._registry, {self.kind: registry.Definition(handler, 5)}):
                    if recovery:
                        self.assertEqual(services.recover_stale_claims(), 1)
                        self.assertEqual(workflow.recover_stale(), 1)
                    self.assertEqual(services.execute_claim(job.pk, 2), "failed")
                    self.assertEqual(workflow.execute_claim(row.pk, 2, handler), "failed")
                job.refresh_from_db()
                row.refresh_from_db()
                self.assertEqual((job.status, job.error_code, job.attempts), ("failed", OUTCOME_UNKNOWN, 2))
                self.assertEqual((row.status, row.error, row.attempts), ("failed", OUTCOME_UNKNOWN, 2))
                for history in (job.history, row.attempt_history):
                    self.assertEqual(list(history.order_by("number").values_list("number", "outcome", "finished_at")),
                                     [(1, "running", None), (2, "running", None)])
                self.assertEqual(services.recover_stale_claims(), 0)
                self.assertEqual(workflow.recover_stale(), 0)
        handler.assert_not_called()


class ExecutionConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_two_workers_commit_one_platform_effect(self):
        studio = owner("iw12-concurrent@example.invalid")
        kind = "iw12.concurrent"
        barrier = Barrier(2)
        def handler(**kwargs):
            from django.db.models import F
            # A committed domain write is visible only once.
            PhotographerProfile.objects.filter(pk=studio.pk).update(business_name="committed")
        def run(pk):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return services.execute(pk)
            finally:
                connections.close_all()
        with patch.dict(registry._registry, {kind: registry.Definition(handler)}):
            job = services.enqueue(photographer_id=studio.pk, kind=kind, event_key="once", target_id=1)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(run, job.pk) for _ in range(2)]
                for future in futures:
                    future.result(timeout=20)
        job.refresh_from_db()
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(job.attempts, 1)
        self.assertEqual(AutomationAttempt.objects.filter(job=job).count(), 1)

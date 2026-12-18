"""Explicit PostgreSQL stale recovery races; isolated synthetic DB effects only."""
from datetime import timedelta
from queue import Queue
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.automation import registry, services
from apps.automation.execution_contracts import OUTCOME_UNKNOWN, stale_claim_age
from apps.automation.models import AutomationAttempt, AutomationJob
from apps.billing.models import Plan
from apps.workflows import execution as workflow
from apps.workflows.models import AutomationExecution, AutomationRule, WorkflowAttempt
from .iw3_fixtures import assert_test_database
from .iw14_concurrency_acceptance import run_pair
from .models import InternalAuditEvent


class IW16RecoveryConcurrencyTests(TransactionTestCase):
    def setUp(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql", "PostgreSQL required for IW16 lock gate")
        # TransactionTestCase flushes migration-seeded rows between tests.
        # Provision the required isolated catalog row before profile signals.
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        self.studio = PhotographerProfile.objects.create(
            user=get_user_model().objects.create_user(email="iw16-race@example.invalid"), slug="iw16-race")
        self.rule = AutomationRule.objects.create(photographer=self.studio, name="Synthetic",
            trigger="booking_confirmed", action="send_contract", enabled=True)
        self.stale = timezone.now() - stale_claim_age() - timedelta(minutes=1)

    def race(self, first, second):
        # Use existing barrier/independent-connection helper with one task per contender.
        tasks = Queue()
        tasks.put(first)
        tasks.put(second)
        return run_pair(lambda: tasks.get_nowait()())

    def effect(self, key):
        InternalAuditEvent.objects.create(category="access", action="iw16.synthetic.effect",
            target_type="synthetic", target_id=key, summary="Synthetic committed effect")

    def row(self, engine, key, broken=False):
        if engine == "platform":
            row = AutomationJob.objects.create(photographer=self.studio, kind="iw16.synthetic",
                event_key=key, target_id=1, max_attempts=5)
            number, _ = services.claim(row.pk)
            AutomationJob.objects.filter(pk=row.pk).update(claimed_at=self.stale)
            if broken:
                AutomationAttempt.objects.filter(job=row, number=number).update(outcome="failed")
            return row, number, services.recover_stale_claims, lambda: services.execute_claim(row.pk, number)
        row = AutomationExecution.objects.create(rule=self.rule, photographer=self.studio,
            event_key=key, trigger=self.rule.trigger, target_type="clients.clientsession", target_id=1)
        number, _ = workflow.claim(row.pk)
        AutomationExecution.objects.filter(pk=row.pk).update(started_at=self.stale)
        if broken:
            WorkflowAttempt.objects.filter(execution=row, number=number).update(outcome="failed")
        def handle(_):
            self.effect(key)
            return True, "Synthetic"
        return row, number, workflow.recover_stale, lambda: workflow.execute_claim(row.pk, number, handle)

    def test_worker_and_recovery_race_never_double_commit(self):
        for engine in ("platform", "workflow"):
            for broken in (False, True):
                with self.subTest(engine=engine, broken=broken):
                    key = f"{engine}-{broken}"
                    def handler(**kwargs):
                        self.effect(key)
                    with patch.dict(registry._registry, {"iw16.synthetic": registry.Definition(handler)}):
                        row, number, scan, execute = self.row(engine, key, broken)
                        self.race(scan, execute)
                        row.refresh_from_db()
                        history = row.history if engine == "platform" else row.attempt_history
                        attempt = history.get(number=number)
                        effects = InternalAuditEvent.objects.filter(action="iw16.synthetic.effect", target_id=key)
                        if broken:
                            self.assertEqual(row.status, "failed")
                            self.assertEqual(row.error_code if engine == "platform" else row.error, OUTCOME_UNKNOWN)
                            self.assertEqual(attempt.outcome, "failed")
                            self.assertIsNone(attempt.finished_at)
                            self.assertEqual(effects.count(), 0)
                        elif row.status == "succeeded":
                            self.assertEqual(attempt.outcome, "succeeded")
                            self.assertIsNotNone(attempt.finished_at)
                            self.assertEqual(effects.count(), 1)
                        else:
                            self.assertEqual(row.status, "retry")
                            self.assertEqual(attempt.outcome, "interrupted")
                            self.assertIsNotNone(attempt.finished_at)
                            self.assertEqual(effects.count(), 0)
                        effect_count = effects.count()
                        # Old claim fenced, repeated scanner has nothing to recover.
                        self.assertEqual(execute(), row.status)
                        self.assertEqual(scan(), 0)
                        self.assertEqual(effects.count(), effect_count)
                        self.assertEqual(history.count(), 1)
                        self.assertEqual(row.attempts, 1)

    def test_duplicate_scanners_and_bounded_query_cost(self):
        for engine in ("platform", "workflow"):
            with self.subTest(engine=engine):
                rows = [self.row(engine, f"{engine}-scan-{i}")[0] for i in range(12)]
                scan = services.recover_stale_claims if engine == "platform" else workflow.recover_stale
                # Competing scans may divide claims but together must recover all
                # rows exactly once. The per-call limit is deliberately small.
                recovered = run_pair(lambda: scan(limit=6))
                self.assertTrue(all(0 <= n <= 6 for n in recovered))
                self.assertEqual(sum(recovered), 12)
                for row in rows:
                    row.refresh_from_db()
                    self.assertEqual(row.status, "retry")
                    attempt = (row.history if engine == "platform" else row.attempt_history).get()
                    self.assertEqual(attempt.outcome, "interrupted")
                    self.assertIsNotNone(attempt.finished_at)
                more = [self.row(engine, f"{engine}-budget-{i}")[0] for i in range(10)]
                with CaptureQueriesContext(connection) as captured:
                    self.assertEqual(scan(limit=10), 10)
                # One selection + transaction framing + bounded evidence read
                # and two writes per row. Allow one extra infrastructure query.
                self.assertLessEqual(len(captured), 34)
                self.assertEqual(scan(), 0)
                for row in more:
                    row.refresh_from_db()
                    self.assertEqual(row.status, "retry")

"""Explicit PostgreSQL connection recovery and durable replay acceptance."""
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.automation import registry, services
from apps.automation.execution_contracts import stale_claim_age
from apps.automation.models import AutomationJob
from apps.billing.models import Plan
from apps.workflows import execution as workflow
from apps.workflows.models import AutomationExecution, AutomationRule
from .iw3_fixtures import assert_test_database, seed_workspaces
from .models import InternalAuditEvent


class EnterpriseRecoveryAcceptance(TransactionTestCase):
    def test_failed_database_transaction_reconnect_and_fenced_replay(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql", "PostgreSQL required for actual SQL failure/reconnect")
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        seed_workspaces(0, 1)
        studio = PhotographerProfile.objects.get(slug="iw3-studio-0")
        rule = AutomationRule.objects.create(photographer=studio, name="Synthetic", enabled=True,
                                              trigger="booking_confirmed", action="send_contract")
        for engine in ("platform", "workflow"):
            with self.subTest(engine=engine):
                key = "iw17-recovery-" + engine
                effects = InternalAuditEvent.objects.filter(action="iw17.synthetic.effect", target_id=key)

                def effect(fail):
                    InternalAuditEvent.objects.create(category="access", action="iw17.synthetic.effect",
                        target_type="synthetic", target_id=key, summary="Synthetic database effect")
                    if fail:
                        # Actual PostgreSQL statement failure in the nested business
                        # transaction, not a network or provider outage.
                        with connection.cursor() as cursor:
                            cursor.execute("SELECT 1 / 0")

                if engine == "platform":
                    row = AutomationJob.objects.create(photographer=studio, kind="iw17.synthetic",
                                                        event_key=key, target_id=1, max_attempts=4)
                    claim, scan = services.claim, services.recover_stale_claims
                    history = row.history
                    claim_field = "claimed_at"
                else:
                    row = AutomationExecution.objects.create(rule=rule, photographer=studio, event_key=key,
                        trigger=rule.trigger, target_type="clients.clientsession", target_id=1, max_attempts=4)
                    claim, scan = workflow.claim, workflow.recover_stale
                    history = row.attempt_history
                    claim_field = "started_at"

                def execute(number, fail=False):
                    if engine == "platform":
                        with patch.dict(registry._registry, {"iw17.synthetic": registry.Definition(
                                lambda **kwargs: effect(fail))}):
                            return services.execute_claim(row.pk, number)
                    def handler(_):
                        effect(fail)
                        return True, "Synthetic"
                    return workflow.execute_claim(row.pk, number, handler)

                first, _ = claim(row.pk)
                self.assertEqual(first, 1)
                self.assertEqual(execute(first, fail=True), "retry")
                self.assertFalse(effects.exists())
                self.assertEqual(history.get(number=first).outcome, "retry")
                # Synthetic clock advance only; never bypass production retry policy.
                type(row).objects.filter(pk=row.pk).update(available_at=timezone.now()-timedelta(seconds=1))
                second, _ = claim(row.pk)
                self.assertEqual(second, 2)
                old = connection.connection
                # Simulate a process losing its DB session after its durable claim.
                self.assertTrue(connection.get_autocommit())
                connection.close()
                connection.ensure_connection()
                self.assertIsNot(connection.connection, old)
                row.refresh_from_db()
                self.assertEqual(row.status, "running")
                self.assertEqual(history.get(number=second).outcome, "running")
                type(row).objects.filter(pk=row.pk).update(**{
                    claim_field: timezone.now()-stale_claim_age()-timedelta(minutes=1)})
                self.assertEqual(scan(), 1)
                self.assertEqual(scan(), 0)
                self.assertEqual(history.get(number=second).outcome, "interrupted")
                type(row).objects.filter(pk=row.pk).update(available_at=timezone.now()-timedelta(seconds=1))
                third, _ = claim(row.pk)
                self.assertEqual(third, 3)
                self.assertEqual(execute(second), "running")
                self.assertEqual(effects.count(), 0)
                self.assertEqual(execute(third), "succeeded")
                self.assertEqual(execute(third), "succeeded")
                self.assertEqual(execute(first), "succeeded")
                self.assertEqual(effects.count(), 1)
                self.assertEqual(list(history.order_by("number").values_list("outcome", flat=True)),
                                 ["retry", "interrupted", "succeeded"])
                row.refresh_from_db()
                self.assertEqual(row.attempts, 3)
                self.assertEqual(row.status, "succeeded")

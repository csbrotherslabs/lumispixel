"""Focused IW12.11–13 source, history, authorization and integration contracts."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, PhotographerProfile
from apps.automation.models import AutomationAttempt, AutomationJob, OperationalException, ExceptionScanCursor
from apps.automation.operational_intelligence import automation_stock, automation_flow, email_stock, email_flow
from apps.automation.reconciliation_health import latest, record
from apps.automation.tasks import reconcile_operational_exceptions
from apps.notifications.models import EmailDelivery, EmailAttempt, EmailIntent, EmailRecipientSuppression, BrevoEmailEvent
from apps.notifications.evidence import digest
from apps.notifications.tasks import reconcile_pending_transactional_emails
from apps.workflows.models import AutomationExecution, AutomationRule, WorkflowAttempt

from .automation_intelligence import history
from .intelligence_contracts import Period, REGISTRY
from .intelligence_risk import _automation_readings, _email_readings
from .intelligence_snapshots import _current_day, capture, sync_registry
from .intelligence_dashboard import dashboard_intelligence
from .models import (Department, EmployeeProfile, InternalRole, MetricAggregationRun, MetricSnapshot,
                     SupportTicket, SupportNotificationEvent, SystemAlert)
from .monitoring_dependencies import automation_reconciliation, email_reconciliation
from .monitoring_engine import latest_checks


class IW12OperationalIntelligenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw12d-admin@example.invalid", password="test")
        cls.customer = User.objects.create_user(email="iw12d-owner@example.invalid", password="test")
        cls.studio = PhotographerProfile.objects.create(user=cls.customer, slug="iw12d-studio")
        cls.engineer = User.objects.create_user(email="iw12d-engineer@example.invalid", password="test",
            account_status=User.AccountStatus.ACTIVE)
        dept = Department.objects.get(code="engineering")
        role = InternalRole.objects.create(name="IW12D engineering", code="iw12d-engineer", department=dept)
        cls.profile = EmployeeProfile.objects.create(user=cls.engineer, employee_id="IW12D-ENGINEER",
            status="active", department=dept, role=role)
        cls.defs = sync_registry()
        cls.rule = AutomationRule.objects.create(photographer=cls.studio, name="Test",
            trigger="booking_confirmed", action="send_contract", enabled=True)

    def setUp(self):
        self.now = timezone.now()
        today = _current_day(self.now).start
        self.period = Period(today-timedelta(days=1), today)

    def job(self, key, **kwargs):
        return AutomationJob.objects.create(photographer=self.studio, kind="fixture", event_key=key,
            target_id=1, **kwargs)

    def workflow(self, key, **kwargs):
        return AutomationExecution.objects.create(photographer=self.studio, rule=self.rule, event_key=key,
            trigger=self.rule.trigger, target_type="booking", target_id=1, **kwargs)

    def delivery(self, key, **kwargs):
        return EmailDelivery.objects.create(idempotency_key=digest(key), event_key=key,
            subject="PRIVATE-IW12D", plain_body="PRIVATE-IW12D", recipients=["one@example.invalid", "two@example.invalid"], **kwargs)

    def test_stock_sources_and_legacy_unknown_are_distinct(self):
        self.job("pending", status="pending", available_at=self.now-timedelta(hours=2))
        self.job("failed", status="failed")
        self.workflow("failed", status="failed")
        self.workflow("legacy", status="failed", error="LegacyExecutionOutcomeUnknown")
        self.workflow("future", status="queued", available_at=self.now+timedelta(hours=1))
        self.workflow("due", status="retry", available_at=self.now-timedelta(hours=1))
        ticket = SupportTicket.objects.create(requester=self.customer, category="other", subject="Fixture", description="Fixture")
        SupportNotificationEvent.objects.create(ticket=ticket, kind="created", status="failed")
        data = automation_stock(self.now)
        self.assertEqual((data["failed"], data["overdue"], data["platform_pending"]), (1, 1, 1))
        self.assertEqual((data["workflow_failed"], data["workflow_uncertain"], data["workflow_overdue"]), (1, 1, 1))
        self.assertEqual(data["support_failed"], 1)

    def test_findings_are_not_completion_or_reconciliation_coverage(self):
        OperationalException.objects.create(source="platform", source_id="1", code="execution_failed")
        OperationalException.objects.create(source="workflow", source_id="2", code="execution_failed",
            status="acknowledged", evidence="unavailable", assigned_to=self.admin)
        OperationalException.objects.create(source="support", source_id="3", code="execution_failed", status="resolved")
        ExceptionScanCursor.objects.create(source="platform", last_completed_at=self.now)
        ExceptionScanCursor.objects.create(source="workflow", last_completed_at=self.now-timedelta(hours=2))
        ExceptionScanCursor.objects.create(source="disabled-source", last_completed_at=self.now)
        data = automation_stock(self.now)
        self.assertEqual((data["exceptions_active"], data["exceptions_unavailable"], data["exceptions_unassigned"]), (2, 1, 1))
        self.assertEqual(data["exception_sources_complete"], 1)
        self.assertGreater(data["exception_sources_expected"], 1)

    def test_attempt_starts_and_ends_have_separate_half_open_grains(self):
        job = self.job("attempts", status="succeeded")
        start, end = self.period.start, self.period.end
        for number, a, b, outcome in (
            (1, start-timedelta(minutes=1), start, "retry"),
            (2, start, end-timedelta(minutes=1), "succeeded"),
            (3, end-timedelta(seconds=1), end, "failed"),
            (4, start+timedelta(hours=1), start, "failed"),
        ):
            AutomationAttempt.objects.create(job=job, number=number, started_at=a, finished_at=b, outcome=outcome)
        workflow = self.workflow("attempt", status="failed")
        WorkflowAttempt.objects.create(execution=workflow, number=1, started_at=start, finished_at=start, outcome="interrupted")
        data = automation_flow(self.period)
        self.assertEqual((data["platform_attempt_starts"], data["platform_attempt_ends"]), (3, 2))
        self.assertEqual((data["platform_attempt_succeeded"], data["platform_attempt_retry"], data["platform_attempt_failed"]), (1, 1, 0))
        self.assertEqual(data["workflow_attempt_interrupted"], 1)
        values = {r.key:r.value for r in _automation_readings(self.period)}
        self.assertEqual(values["automation.platform_attempt_success_rate"], Decimal(50))
        self.assertEqual(values["automation.platform_attempt_seconds"], Decimal(43200))

    def test_email_evidence_units_and_current_stock(self):
        start = self.period.start
        row = self.delivery("sent", status="sent", attempt_count=1)
        EmailDelivery.objects.filter(pk=row.pk).update(created_at=start)
        EmailAttempt.objects.create(delivery=row, number=1, started_at=start, finished_at=start,
            transport="brevo", provider_message_id="test-id", outcome="sent")
        for i, delivery in enumerate((row, None)):
            event = BrevoEmailEvent.objects.create(delivery=delivery, fingerprint=digest(str(i)),
                provider_message_id="test-id", recipient_hash=digest("one@example.invalid"),
                event="delivered", occurred_at=int(start.timestamp()*1000))
            BrevoEmailEvent.objects.filter(pk=event.pk).update(received_at=start)
        self.delivery("blocked", status="retry", last_error="PayloadDecryptionFailed")
        intent = EmailIntent.objects.create(key=digest("intent"), event_key="missing")
        EmailIntent.objects.filter(pk=intent.pk).update(created_at=self.now-timedelta(hours=1))
        EmailRecipientSuppression.objects.create(recipient_hash=digest("one@example.invalid"), reason="hard_bounce")
        stock = email_stock(self.now)
        self.assertEqual((stock["blocked"], stock["missing_intents"], stock["active_suppressions"]), (1, 1, 1))
        flow = email_flow(self.period)
        self.assertEqual((flow["attempt_sent"], flow["events_received"], flow["events_unmatched"]), (1, 2, 1))
        values = {r.key:r.value for r in _email_readings(self.period)}
        self.assertEqual((values["email.created"], values["email.accepted"], values["email.partial_delivery"]), (1, 1, 1))
        self.assertEqual(values["email.provider_delivered"], 0)
        self.assertEqual(values["email.delivery_rate"], 0)
        self.assertEqual(values["email.attempt_seconds"], 0)

    def test_capture_registers_and_publishes_all_operational_keys(self):
        keys = {k for k in REGISTRY if k.startswith(("automation.", "email."))}
        readings = _automation_readings(self.period) + _email_readings(self.period)
        self.assertEqual(len(readings), len(keys))
        self.assertEqual({r.key for r in readings}, keys)
        run = capture(self.admin, self.period)
        self.assertIn(run.status, ("succeeded", "partial"))
        published = set(MetricSnapshot.objects.filter(run=run, definition__key__in=keys).values_list("definition__key", flat=True))
        self.assertEqual(published, keys)
        data = history(self.admin, "automation", 7)["metrics"]
        self.assertIsNone(data["automation.platform_attempt_success_rate"]["summary"]["value"])
        self.assertEqual(data["automation.failed"]["summary"]["value"], 0)

    def put(self, key, day, value, run=None, stale=False):
        run = run or MetricAggregationRun.objects.create(requested_start=day.start,
            requested_end=day.end, status="partial", finished_at=self.now)
        MetricSnapshot.objects.create(definition=self.defs[key], run=run, period_start=day.start,
            period_end=day.end, status="measured", value=value, calculated_at=min(self.now,day.end-timedelta(minutes=1)),
            refresh_failed_at=self.now if stale else None)
        return run

    def test_history_weighted_and_gaps_not_zero(self):
        today = _current_day(self.now).start
        for offset in range(7,0,-1):
            day = Period(today-timedelta(days=offset), today-timedelta(days=offset-1))
            n, d = (1, 10) if offset==7 else (1, 1)
            run = self.put("automation.platform_attempt_ends", day, d)
            self.put("automation.platform_attempt_succeeded", day, n, run=run)
        data = history(self.admin, "automation", 7)["metrics"]
        self.assertEqual(data["automation.platform_attempt_success_rate"]["summary"]["value"], Decimal("43.750000"))
        self.assertEqual(data["automation.platform_attempt_success_rate"]["summary"]["coverage"], 7)
        self.assertIsNone(data["automation.platform_attempt_starts"]["summary"]["value"])
        MetricSnapshot.objects.filter(definition__key="automation.platform_attempt_succeeded", period_start=self.period.start).delete()
        self.assertIsNone(history(self.admin, "automation", 7)["metrics"]["automation.platform_attempt_success_rate"]["summary"]["value"])

    def test_history_stock_is_current_not_sum_and_snapshot_only(self):
        self.put("automation.failed", self.period, 50)
        self.put("automation.failed", _current_day(self.now), 2, stale=True)
        with self.assertNumQueries(2):
            data = history(self.admin, "automation", 90)["metrics"]["automation.failed"]
        self.assertEqual(data["summary"]["value"], 2)
        self.assertEqual(data["summary"]["status"], "stale")
        self.assertEqual(data["series"][-1]["value"], 50)
        self.assertIsNone(data["series"][0]["value"])

    def test_history_and_executive_cards_enforce_capability(self):
        for name in ("automation_history", "email_history"):
            url = reverse("internal_ops:"+name)
            for user in (self.customer, self.engineer):
                self.client.force_login(user)
                self.assertEqual(self.client.get(url).status_code, 403)
            self.client.force_login(self.admin)
            self.assertEqual(self.client.post(url).status_code, 405)
            self.assertEqual(self.client.get(url, {"days": 91}).status_code, 400)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assertNotContains(response, "PRIVATE-IW12D")
        with self.assertRaises(PermissionDenied):
            history(self.engineer, "email")
        data = dashboard_intelligence(self.engineer, self.profile, "7")
        keys = {card["key"] for section in data["sections"] for card in section["cards"]}
        self.assertFalse(any(k.startswith(("email.", "automation.")) for k in keys))

    def test_reconciliation_state_fenced_and_stale_is_unavailable(self):
        self.assertEqual(automation_reconciliation()[0], "unavailable")
        start = self.now-timedelta(minutes=2)
        record("exceptions", start, "failed")
        record("exceptions", start-timedelta(minutes=1), "completed")
        self.assertEqual(automation_reconciliation()[0], "unhealthy")
        record("exceptions", start+timedelta(minutes=1), "completed")
        self.assertEqual(automation_reconciliation()[0], "healthy")
        self.assertEqual(latest("exceptions", self.now+timedelta(hours=1))["state"], "Stale")

    @patch("apps.automation.exceptions.reconcile", return_value={"rechecked":0, "candidates":0})
    def test_exception_worker_persists_outcome(self, reconcile):
        self.assertEqual(reconcile_operational_exceptions.run(), {"rechecked":0, "candidates":0})
        self.assertEqual(latest("exceptions")["state"], "Healthy")
        reconcile.side_effect = RuntimeError("PRIVATE-IW12D")
        with self.assertRaises(RuntimeError):
            reconcile_operational_exceptions.run()
        self.assertEqual(latest("exceptions")["state"], "Failed")

    @patch("apps.notifications.tasks._reconcile_pending_transactional_emails", return_value=(2, False))
    def test_email_worker_persists_degraded_outcome(self, work):
        self.assertEqual(reconcile_pending_transactional_emails.run(), 2)
        self.assertEqual(email_reconciliation()[0], "degraded")
        work.return_value = (0, True)
        self.assertEqual(reconcile_pending_transactional_emails.run(), 0)
        self.assertEqual(email_reconciliation()[0], "healthy")

    def test_system_monitor_excludes_automation_signal_for_engineering(self):
        admin = {row["key"] for row in latest_checks(self.admin, None)}
        engineering = {row["key"] for row in latest_checks(self.engineer, self.profile)}
        self.assertIn("automation.reconciliation", admin)
        self.assertNotIn("automation.reconciliation", engineering)
        self.assertIn("platform.email_reconciliation", engineering)
        self.assertFalse(SystemAlert.objects.filter(key="automation.reconciliation").exists())


    def test_iw11_owns_reconciliation_incident_and_deduplicates_source_samples(self):
        from . import monitoring_engine as engine
        from .monitoring_contracts import registry
        from .models import SystemIncident
        contract = next(c for c in registry() if c.key=="automation.reconciliation")
        now = self.now
        def sample(index, status, source_offset):
            run = engine.request_run("command", key="iw12d-heartbeat-"+str(index))
            stamp = now-timedelta(seconds=50-index)
            source_at = now-timedelta(seconds=60-source_offset)
            engine.publish(run.pk, engine.claim(run.pk), [(contract, stamp, status, None, "", {}, source_at)])
        sample(1, "unhealthy", 1)
        sample(2, "unhealthy", 1)
        self.assertFalse(SystemIncident.objects.filter(dependency=contract.key).exists())
        sample(3, "unhealthy", 2)
        incident = SystemIncident.objects.get(dependency=contract.key)
        self.assertEqual(incident.status, "detected")
        sample(4, "healthy", 3)
        sample(5, "healthy", 4)
        incident.refresh_from_db()
        self.assertEqual(incident.status, "recovery_verification")
        self.assertEqual(SystemAlert.objects.filter(key=contract.key).count(), 1)

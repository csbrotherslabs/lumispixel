from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.automation.models import AutomationJob, OperationalException
from apps.automation.test_iw12_execution import owner
from apps.notifications.models import EmailDelivery, EmailIntent
from apps.workflows.models import AutomationExecution, AutomationRule
from .models import InternalAuditEvent


class AutomationWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw12e@example.invalid", password="test")
        cls.studio = owner("iw12e-owner@example.invalid")
        cls.job = AutomationJob.objects.create(photographer=cls.studio, kind="test", event_key="fixture",
            target_id=1, status="failed", error_code="PRIVATE-DIAGNOSTIC")
        cls.finding = OperationalException.objects.create(source="platform", source_id=str(cls.job.pk),
            code="execution_failed")
        cls.delivery = EmailDelivery.objects.create(idempotency_key="e"*64, event_key="fixture",
            subject="PRIVATE-SUBJECT", plain_body="PRIVATE-BODY", recipients=["private@example.invalid"],
            status="uncertain", last_error="PRIVATE-DIAGNOSTIC")
        cls.center = reverse("internal_ops:automation_center")
        cls.email = reverse("internal_ops:email_operations")
        cls.action = reverse("internal_ops:automation_finding_action", args=[cls.finding.pk])

    def setUp(self):
        self.client.force_login(self.admin)

    def test_sections_render_without_sensitive_data(self):
        routes = [(self.center, s) for s in ("overview", "jobs", "workflows", "support", "finance", "findings", "trends")]
        routes += [(self.email, s) for s in ("activity", "evidence", "trends")]
        routes += [(reverse("internal_ops:email_exceptions"), ""),
                   (reverse("internal_ops:email_delivery_detail", args=[self.delivery.pk]), "")]
        for path, section in routes:
            with self.subTest(path=path, section=section):
                response = self.client.get(path, {"section": section})
                self.assertContains(response, 'aria-label="Automation and email sections"')
                self.assertIn("no-store", response.headers["Cache-Control"])
                for marker in ("PRIVATE-DIAGNOSTIC", "PRIVATE-SUBJECT", "PRIVATE-BODY", "private@example.invalid"):
                    self.assertNotContains(response, marker)

    def test_action_requires_post_csrf_and_authorization(self):
        self.assertEqual(self.client.get(self.action).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(self.action, {"action":"assign", "reason":"Review"}).status_code, 403)
        self.client.force_login(self.studio.user)
        for url in (self.center, self.email):
            self.assertEqual(self.client.get(url, {"section":"trends"}).status_code, 403)
        self.assertEqual(self.client.post(self.action, {"action":"assign", "reason":"Review"}).status_code, 403)

    def test_assign_self_and_acknowledge_use_existing_audit(self):
        for action in ("assign", "acknowledge"):
            response = self.client.post(self.action, {"action":action, "reason":"Case 12",
                "assignee_id":str(self.studio.user_id)})
            self.assertRedirects(response, self.center+"?section=findings", fetch_redirect_response=False)
            self.assertTrue(InternalAuditEvent.objects.filter(action="automation.exception."+action).exists())
        self.finding.refresh_from_db()
        self.assertEqual(self.finding.assigned_to_id, self.admin.pk)
        self.assertEqual(self.finding.status, "acknowledged")

    def test_invalid_resolution_preserves_finding(self):
        response = self.client.post(self.action, {"action":"resolve", "reason":"Case 12"}, follow=True)
        self.assertContains(response, "Action unavailable")
        self.finding.refresh_from_db()
        self.assertEqual(self.finding.status, "open")

    def test_legacy_workflow_and_search(self):
        rule = AutomationRule.objects.create(photographer=self.studio, name="Fixture",
            trigger="booking_confirmed", action="send_contract")
        row = AutomationExecution.objects.create(photographer=self.studio, rule=rule, event_key="fixture",
            trigger=rule.trigger, target_type="booking", target_id=1, status="failed",
            error="LegacyExecutionOutcomeUnknown")
        response = self.client.get(self.center, {"section":"workflows", "q":row.pk})
        self.assertContains(response, "Outcome unknown")
        self.assertNotContains(response, "Retry failed job")
        self.assertContains(self.client.get(self.center, {"q":"invalid"}), "No matching platform jobs")

    def test_iw16_platform_uncertain_outcome_hides_retry_action(self):
        AutomationJob.objects.filter(pk=self.job.pk).update(error_code="LegacyExecutionOutcomeUnknown")
        response = self.client.get(self.center, {"section": "jobs", "q": self.job.pk})
        self.assertContains(response, "Outcome unknown")
        self.assertNotContains(response, "Retry failed job")
        self.assertNotContains(response, "LegacyExecutionOutcomeUnknown")

    def test_activity_skips_business_reconciliation(self):
        with patch("apps.notifications.business_reconciliation.snapshot") as business:
            self.client.get(self.email)
            business.assert_not_called()
        intent = EmailIntent.objects.create(key="f"*64, event_key="test")
        EmailIntent.objects.filter(pk=intent.pk).update(created_at=timezone.now()-timedelta(hours=1))
        response = self.client.get(self.email, {"section":"evidence"})
        self.assertContains(response, f"Intent #{intent.pk}")

    def test_trends_skip_live_scans_and_constrain_metric(self):
        with patch("apps.automation.email_monitoring.email_snapshot") as live, patch(
                "apps.dashboard.financial_automation.financial_metrics") as financial:
            response = self.client.get(self.email, {"section":"trends", "metric":"finance.outstanding","days":90})
            self.assertEqual(response.context["metric_key"], "email.delivery_rate")
            self.assertEqual(len(response.context["metric"]["series"]), 90)
            self.assertContains(response, "No historical observations")
            self.client.get(self.center, {"section":"trends"})
            live.assert_not_called()
            financial.assert_not_called()

    def test_exception_filter_preserves_uncertain_review(self):
        url = reverse("internal_ops:email_exceptions")
        self.assertContains(self.client.get(url, {"status":"uncertain"}), "Record verified outcome")
        self.assertNotContains(self.client.get(url, {"status":"dead"}), "Record verified outcome")

    def test_overview_default_priority_drilldown_and_privacy(self):
        from apps.automation.models import AutomationAttempt
        now = timezone.now()
        AutomationAttempt.objects.create(job=self.job, number=1, started_at=now-timedelta(minutes=1),
            finished_at=now, outcome="failed", error_code="PRIVATE-DIAGNOSTIC")
        OperationalException.objects.create(source="support", source_id="888", code="execution_overdue")
        InternalAuditEvent.objects.create(category="system", action="automation.retry",
            summary="PRIVATE-DIAGNOSTIC", reason="PRIVATE-DIAGNOSTIC")
        response = self.client.get(self.center)
        self.assertEqual(response.context["section"], "overview")
        o = response.context["overview"]
        self.assertEqual(o["health"], "Critical")
        self.assertEqual(o["failed_jobs"], 1)
        self.assertEqual(o["attention"][0]["pk"], self.finding.pk)
        self.assertEqual(o["recent_failures"][0]["record"], self.job.pk)
        self.assertEqual(o["recovery"][0]["label"], "Platform retry requested")
        self.assertIsNone(o["trend"]["rate"])
        self.assertContains(response, "Attention required")
        self.assertNotContains(response, "PRIVATE-DIAGNOSTIC")
        detail = self.client.get(o["attention"][0]["url"])
        self.assertEqual([row.pk for row in detail.context["findings"]], [self.finding.pk])
        self.finding.status = "resolved"
        self.finding.save(update_fields=["status"])
        self.assertEqual(self.client.get(o["attention"][0]["url"]).context["findings"][0].status, "resolved")
        self.assertEqual(self.client.get(self.center, {"status": "failed"}).context["section"], "jobs")
        self.client.force_login(self.studio.user)
        self.assertEqual(self.client.get(self.center).status_code, 403)

    def test_overview_never_infers_healthy_from_missing_worker_evidence(self):
        AutomationJob.objects.filter(pk=self.job.pk).update(status="succeeded")
        OperationalException.objects.filter(pk=self.finding.pk).update(status="resolved")
        EmailDelivery.objects.filter(pk=self.delivery.pk).update(status="sent")
        response = self.client.get(self.center)
        self.assertEqual(response.context["overview"]["health"], "Unavailable")

    def test_overview_closed_day_weighted_success_and_gap(self):
        from .automation_overview import HISTORY_KEYS, execution_trend
        from .intelligence_snapshots import _current_day, sync_registry
        from .models import MetricAggregationRun, MetricSnapshot
        now = timezone.now()
        today = _current_day(now).start
        definitions = sync_registry()
        for offset in range(7, 0, -1):
            start = today-timedelta(days=offset)
            end = start+timedelta(days=1)
            run = MetricAggregationRun.objects.create(requested_start=start, requested_end=end,
                status="partial", finished_at=now)
            # One high-volume day has a different success rate. Retries count
            # in the denominator but are neither success nor terminal failure.
            values = (10, 3, 4, 10, 2, 4) if offset == 7 else (1, 1, 0, 1, 1, 0)
            MetricSnapshot.objects.bulk_create([MetricSnapshot(definition=definitions[key], run=run,
                period_start=start, period_end=end, status="measured", calculated_at=now, value=value)
                for key, value in zip(HISTORY_KEYS, values)])
        trend = execution_trend(self.admin, now)
        self.assertEqual(trend["coverage"], 7)
        self.assertEqual(trend["ends"], 32)
        self.assertEqual(trend["rate"], Decimal(100)*17/32)
        MetricSnapshot.objects.filter(definition__key=HISTORY_KEYS[-1], period_start=today-timedelta(days=1)).delete()
        trend = execution_trend(self.admin, now)
        self.assertEqual(trend["coverage"], 6)
        self.assertIsNone(trend["rate"])
        self.assertIsNone(trend["points"][-1]["success"])

    def test_overview_domain_metrics_and_empty_chart(self):
        response = self.client.get(self.center)
        overview = response.context["overview"]
        domains = {domain["label"]: domain for domain in overview["domains"]}
        self.assertIn("Platform jobs", overview["affected"])
        self.assertEqual(domains["Platform jobs"]["failed"], 1)
        self.assertIsNone(domains["Financial automation"]["active"])
        self.assertIsNone(domains["Financial automation"]["failed"])
        self.assertEqual(dict(domains["Email operations"]["signals"])["Uncertain"], 1)
        self.assertContains(response, "No historical observations yet.")
        self.assertNotContains(response, "Daily values and evidence")

    def test_financial_cards_group_every_existing_metric(self):
        metrics = dict(upcoming_payments=None, late_payments=2, invoices_issued=3,
            payments_processed=4, invoices_sent=5, receipts_sent=6, failed_financial_emails=7)
        with patch("apps.dashboard.financial_automation.financial_metrics", return_value=metrics):
            response = self.client.get(self.center, {"section": "finance"})
        self.assertContains(response, "Invoices &amp; payments")
        self.assertContains(response, "Email submissions")
        groups = response.context["financial_groups"]
        self.assertEqual([len(group["metrics"]) for group in groups], [4, 3])
        grouped = {label: value for group in groups for label, value in group["metrics"]}
        self.assertEqual(grouped, response.context["financial_metrics"])
        self.assertContains(response, "Unavailable")

    def test_single_page_exception_queue_omits_pagination(self):
        response = self.client.get(reverse("internal_ops:email_exceptions"), {"status": "uncertain"})
        self.assertContains(response, "Record verified outcome")
        self.assertNotContains(response, 'aria-label="Delivery exception pages"')

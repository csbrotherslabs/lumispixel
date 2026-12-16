from datetime import timedelta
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
        routes = [(self.center, s) for s in ("jobs", "workflows", "support", "finance", "findings", "trends")]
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

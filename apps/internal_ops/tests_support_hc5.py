from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import EmailDelivery, Notification
from .models import Department, EmployeeProfile, InternalRole, InternalAuditEvent, SupportTicket, SupportTicketComment, SupportNotificationEvent
from .support_notification_events import process_event, record_event, scan_due_events


class SupportOperationsHC5Tests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.support = Department.objects.get(code="customer-support")
        self.engineering = Department.objects.get(code="engineering")
        self.customer = User.objects.create_user(email="hc5-customer@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.manager = self.employee("manager", self.support)
        self.specialist = self.employee("specialist", self.engineering)
        self.admin = User.objects.create_superuser(email="hc5-admin@example.com", password="test-pass-123")
        self.ticket = SupportTicket.objects.create(requester=self.customer, category="technical",
            subject="Sensitive subject", description="Sensitive description", queue=self.support)
        self.detail = reverse("internal_ops:ticket_detail", args=[self.ticket.reference])
        self.client.force_login(self.manager.user)

    def employee(self, key, department):
        User = get_user_model()
        user = User.objects.create_user(email=f"hc5-{key}@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        role = InternalRole.objects.create(name=key, code=f"hc5-{key}", department=department)
        return EmployeeProfile.objects.create(user=user, employee_id=f"HC5-{key}", department=department,
            role=role, status=EmployeeProfile.Status.ACTIVE)

    def payload(self, **kwargs):
        return {"action": "update", "status": "in_progress", "priority": "high",
            "queue": str(self.support.pk), "assignee": str(self.manager.pk), "due_at": "", **kwargs}

    def test_unrelated_employee_cannot_access_ticket_or_support_audit(self):
        audit = InternalAuditEvent.objects.create(category="support", action="support.intake.created",
            target_type="support_ticket", target_id=self.ticket.reference, summary="Sensitive audit")
        self.client.force_login(self.specialist.user)
        response = self.client.get(reverse("internal_ops:tickets"))
        self.assertNotContains(response, self.ticket.reference)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.client.post(self.detail, {"action": "note", "body": "Forbidden"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("internal_ops:audit_detail", args=[audit.pk])).status_code, 404)
        self.assertEqual(self.ticket.comments.count(), 0)

    def test_routed_specialist_can_collaborate_but_not_reassign(self):
        self.client.post(self.detail, self.payload(queue=str(self.engineering.pk), assignee=str(self.specialist.pk)))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee_id, self.specialist.pk)
        self.client.force_login(self.specialist.user)
        self.assertContains(self.client.get(self.detail), "Support managers control routing")
        self.assertEqual(self.client.post(self.detail, self.payload()).status_code, 403)
        self.assertEqual(self.client.post(self.detail, {"action": "note", "body": "Investigating"}).status_code, 302)
        self.assertTrue(self.ticket.comments.filter(is_internal=True, author_employee=self.specialist).exists())
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee_id, self.specialist.pk)
        self.specialist.role.is_active = False
        self.specialist.role.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.client.get(reverse("internal_ops:tickets")).status_code, 403)

    def test_revoked_assignment_conceals_ticket_without_writes(self):
        self.ticket.queue = self.engineering
        self.ticket.assignee = self.specialist
        self.ticket.save(update_fields=["queue", "assignee"])
        self.client.force_login(self.specialist.user)
        self.assertEqual(self.client.get(self.detail).status_code, 200)
        InternalRole.objects.filter(pk=self.specialist.role_id).update(is_active=False)
        missing = reverse("internal_ops:ticket_detail", args=["LP-NOTFOUND"])
        before = InternalAuditEvent.objects.count()
        for url in (self.detail, missing):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, {"action": "note", "body": "Denied"}).status_code, 404)
        self.assertEqual(self.ticket.comments.count(), 0)
        self.assertEqual(InternalAuditEvent.objects.count(), before)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)

    def test_ticket_detail_preserves_workspace_authentication_boundary(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.detail).status_code, 302)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.detail).status_code, 403)
        self.client.force_login(self.specialist.user)
        EmployeeProfile.objects.filter(pk=self.specialist.pk).update(status=EmployeeProfile.Status.SUSPENDED)
        self.assertEqual(self.client.get(self.detail).status_code, 403)

    def test_invalid_assignment_and_due_date_are_rejected_atomically(self):
        for payload in (self.payload(assignee=str(self.specialist.pk)), self.payload(due_at="not-a-date")):
            self.assertEqual(self.client.post(self.detail, payload).status_code, 302)
            self.ticket.refresh_from_db()
            self.assertEqual(self.ticket.status, SupportTicket.Status.OPEN)
            self.assertIsNone(self.ticket.assignee_id)
        self.assertFalse(SupportNotificationEvent.objects.filter(ticket=self.ticket).exists())

    def test_stale_browser_update_does_not_overwrite_newer_state(self):
        version = self.client.get(self.detail).context["ticket_version"]
        SupportTicket.objects.filter(pk=self.ticket.pk).update(status=SupportTicket.Status.WAITING_CUSTOMER)
        self.client.post(self.detail, self.payload(version=version))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, SupportTicket.Status.WAITING_CUSTOMER)
        self.assertIsNone(self.ticket.assignee_id)

    def test_dashboard_metrics_include_overdue_and_first_response(self):
        now = timezone.now()
        SupportTicket.objects.filter(pk=self.ticket.pk).update(created_at=now-timedelta(hours=3), due_at=now-timedelta(hours=1))
        comment = SupportTicketComment.objects.create(ticket=self.ticket, author_employee=self.manager, body="First public reply")
        SupportTicketComment.objects.filter(pk=comment.pk).update(created_at=now-timedelta(hours=2))
        response = self.client.get(reverse("internal_ops:support_command"))
        self.assertEqual(response.context["readings"]["overdue"], 1)
        self.assertEqual(response.context["readings"]["unassigned"], 1)
        self.assertEqual(response.context["readings"]["response_seconds"], 3600)
        directory = self.client.get(reverse("internal_ops:tickets"), {"overdue": "1"})
        self.assertEqual(len(directory.context["tickets"]), 1)

    def test_notification_failure_recovery_is_idempotent(self):
        self.client.force_login(self.customer)
        with patch("apps.notifications.email_delivery.queue_transactional_email", side_effect=RuntimeError("Unavailable")):
            response = self.client.post(reverse("support_help_center"), {"category": "technical",
                "description": "Do not include this in email"})
        self.assertEqual(response.status_code, 302)
        ticket = SupportTicket.objects.exclude(pk=self.ticket.pk).get(requester=self.customer)
        event = SupportNotificationEvent.objects.get(ticket=ticket)
        self.assertEqual(event.status, SupportNotificationEvent.Status.RETRY)
        self.assertFalse(EmailDelivery.objects.filter(event_key__startswith="support.").exists())
        SupportNotificationEvent.objects.filter(pk=event.pk).update(available_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(scan_due_events(), 1)
        event.refresh_from_db()
        self.assertEqual(event.status, SupportNotificationEvent.Status.QUEUED)
        rows = EmailDelivery.objects.filter(event_key__startswith="support.")
        self.assertEqual(rows.count(), 2)
        for row in rows:
            self.assertNotIn(ticket.description, row.plain_body)
            self.assertNotIn(ticket.description, row.html_body)
        self.assertEqual(Notification.objects.filter(recipient=self.manager.user,
            metadata__support_ticket_reference=ticket.reference).count(), 1)
        process_event(event.pk)
        self.assertEqual(rows.count(), 2)
        self.assertEqual(Notification.objects.filter(recipient=self.manager.user,
            metadata__support_ticket_reference=ticket.reference).count(), 1)

    def test_exhausted_recovery_requires_superuser_and_reason(self):
        event = record_event(self.ticket, "created")
        SupportNotificationEvent.objects.filter(pk=event.pk).update(status="failed", attempts=5)
        retry_url = reverse("internal_ops:support_notification_retry", args=[event.pk])
        self.assertEqual(self.client.post(retry_url, {"reason": "Recover"}).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(retry_url, {"reason": ""})
        event.refresh_from_db()
        self.assertEqual(event.status, "failed")
        self.client.post(retry_url, {"reason": "Provider restored"})
        event.refresh_from_db()
        self.assertEqual(event.status, "retry")
        self.assertEqual(event.max_attempts, 10)
        self.assertTrue(InternalAuditEvent.objects.filter(action="support.notification.retry", reason="Provider restored").exists())

    def test_superseded_status_notification_does_not_send(self):
        event = record_event(self.ticket, "status", old_status="open", status="in_progress")
        self.assertEqual(process_event(event.pk), "superseded")
        self.assertFalse(EmailDelivery.objects.filter(event_key__startswith="support.").exists())

    def test_closed_ticket_rejects_staff_public_reply_but_allows_note(self):
        SupportTicket.objects.filter(pk=self.ticket.pk).update(status="closed")
        self.client.post(self.detail, {"action": "reply", "body": "No reply"})
        self.assertEqual(self.ticket.comments.count(), 0)
        self.client.post(self.detail, {"action": "note", "body": "Private final note"})
        self.assertTrue(self.ticket.comments.filter(is_internal=True).exists())
        self.assertFalse(SupportNotificationEvent.objects.filter(ticket=self.ticket).exists())

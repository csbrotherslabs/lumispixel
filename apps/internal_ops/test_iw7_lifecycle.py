"""Consolidated IW7 C acceptance: evidence, authority, revocation and replay."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.notifications.lifecycle import purge_sensitive_payloads
from apps.notifications.models import EmailDelivery, EmailSupersession
from .access import eligible_employee
from .employee_lifecycle import (acknowledge_onboarding, execute_employee_access,
    request_employee_access, withdraw_employee_access)
from .employee_services import EmployeeManagementError, send_employee_invitation, update_employee
from .governance import create_approval, decide_approval
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole, SupportTicket

User = get_user_model()


def make_staff(tag, dept, role, *, password="Test-password-841!", manager=None):
    user = User.objects.create_user(email=f"iw7c-{tag}@example.invalid", password=password,
        first_name=tag, account_status="active", email_verified=True)
    return EmployeeProfile.objects.create(user=user, employee_id=f"IW7C-{tag.upper()}",
        department=dept, role=role, status="active", manager=manager)


def request_change(actor, target, *, status="suspended", dept=None, role=None):
    return request_employee_access(actor, target.employee_id, expected_revision=target.access_revision,
        status=status, department_id=dept.pk if dept else target.department_id,
        role_id=role.pk if role else target.role_id, reason="Personnel review")


def approve(approval, reviewer):
    return decide_approval(approval=approval, reviewer_user=reviewer,
        reviewer_employee=getattr(reviewer, "employee_profile", None), decision="approved", note="Independent review")


class EmployeeLifecycleAcceptance(TestCase):
    @classmethod
    def setUpTestData(cls):
        hr = Department.objects.get(code="human-resources")
        executive = Department.objects.get(code="executive")
        engineering = Department.objects.get(code="engineering")
        cls.hr_role = InternalRole.objects.create(name="HR", code="iw7c-hr", department=hr)
        cls.exec_role = InternalRole.objects.create(name="Executive", code="iw7c-exec", department=executive, is_executive=True)
        cls.role = InternalRole.objects.create(name="Engineer", code="iw7c-eng", department=engineering)
        cls.hr = make_staff("hr", hr, cls.hr_role)
        cls.reviewer = make_staff("reviewer", executive, cls.exec_role)
        cls.target = make_staff("target", engineering, cls.role)
        cls.peer = make_staff("peer", engineering, cls.role)
        cls.admin = User.objects.create_superuser(email="iw7c-admin@example.invalid", password="Test1234!")
        cls.admin2 = User.objects.create_superuser(email="iw7c-admin2@example.invalid", password="Test1234!")

    def test_onboarding_acknowledgement_is_self_only_and_idempotent(self):
        url = reverse("internal_ops:employee_acknowledge")
        self.client.force_login(self.target.user)
        page = self.client.get(reverse("internal_ops:employee_onboarding"))
        self.assertContains(page, "Your onboarding")
        self.assertNotContains(page, self.peer.employee_id)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {}).status_code, 400)
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"confirm": "acknowledge", "employee_id": self.peer.employee_id}).status_code, 302)
        self.target.refresh_from_db()
        self.peer.refresh_from_db()
        self.assertIsNotNone(self.target.onboarding_acknowledged_at)
        self.assertIsNone(self.peer.onboarding_acknowledged_at)
        self.assertEqual(InternalAuditEvent.objects.filter(action="employee.onboarding.acknowledged",
            target_id=self.target.employee_id).count(), 1)
        self.client.force_login(self.hr.user)
        response = self.client.get(reverse("internal_ops:employee_onboarding"), {"state": "acknowledged"})
        self.assertEqual([row.pk for row in response.context["rows"]], [self.target.pk])

    def test_purged_invitation_evidence_and_queue_audit(self):
        row = send_employee_invitation(None, self.target)
        EmailDelivery.objects.filter(pk=row.pk).update(status="sent", sent_at=timezone.now())
        purge_sensitive_payloads()
        row.refresh_from_db()
        self.assertEqual(row.lifecycle_context, {})
        self.client.force_login(self.hr.user)
        response = self.client.get(reverse("internal_ops:employee_detail", args=[self.target.employee_id]))
        self.assertEqual(response.context["invitation_summary"]["status"], "Sent")
        self.assertNotContains(response, row.event_key)
        self.assertEqual(InternalAuditEvent.objects.filter(action="employee.invitation.queued",
            target_id=self.target.employee_id).count(), 1)

    def test_governed_suspend_reactivate_preserves_account_and_revokes_sessions(self):
        session = Client()
        session.force_login(self.target.user)
        self.assertEqual(session.get(reverse("internal_ops:employees")).status_code, 200)
        old_generation = self.target.user.session_generation
        row = send_employee_invitation(None, self.target)
        approval = request_change(self.hr.user, self.target)
        self.assertEqual(approval.status, "pending")
        with self.assertRaises(EmployeeManagementError):
            request_change(self.hr.user, self.target)
        with self.assertRaises(PermissionError):
            execute_employee_access(self.admin, approval.pk, note="Not approved")
        approve(approval, self.reviewer.user)
        with self.assertRaises(PermissionError):
            execute_employee_access(self.reviewer.user, approval.pk, note="Same reviewer")
        changed = execute_employee_access(self.admin, approval.pk, note="Reviewed suspension")
        self.assertEqual(changed.status, "suspended")
        changed.user.refresh_from_db()
        self.assertEqual(changed.user.account_status, "active")
        self.assertTrue(changed.user.is_active)
        self.assertTrue(changed.user.check_password("Test-password-841!"))
        self.assertEqual(changed.user.session_generation, old_generation + 1)
        row.refresh_from_db()
        self.assertEqual(row.status, "cancelled")
        self.assertIsNone(EmailSupersession.objects.get(scope=row.supersession_scope).current_id)
        self.assertFalse(eligible_employee(changed))
        self.assertEqual(session.get(reverse("internal_ops:employees")).status_code, 302)
        with self.assertRaises(PermissionError):
            execute_employee_access(self.admin, approval.pk, note="Replay")
        next_approval = request_change(self.hr.user, changed, status="active")
        approve(next_approval, self.reviewer.user)
        restored = execute_employee_access(self.admin, next_approval.pk, note="Reactivated")
        self.assertTrue(eligible_employee(restored))
        self.assertEqual(restored.access_revision, 2)
        self.assertEqual(session.get(reverse("internal_ops:employees")).status_code, 302)
        approval.refresh_from_db()
        self.assertEqual(approval.status, "executed")

    def test_privileged_assignment_and_old_edit_bypass_denied(self):
        with self.assertRaises(PermissionError):
            request_change(self.hr.user, self.target, status="active", dept=self.reviewer.department, role=self.exec_role)
        with self.assertRaises(EmployeeManagementError):
            update_employee(employee=self.target, actor_user=self.reviewer.user, actor_employee=self.reviewer,
                first_name="Target", last_name="", title="", department=self.reviewer.department,
                role=self.exec_role, manager=None, status="active", hire_date=None, reason="Bypass")
        approval = request_change(self.reviewer.user, self.target, status="active",
            dept=self.reviewer.department, role=self.exec_role)
        approve(approval, self.admin)
        with self.assertRaises(PermissionError):
            execute_employee_access(self.admin, approval.pk, note="Same reviewer")
        self.client.force_login(self.admin2)
        response = self.client.get(reverse("internal_ops:approval_detail", args=[approval.reference]))
        self.assertContains(response, "Execute employee change")
        response = self.client.post(reverse("internal_ops:employee_access_execute", args=[approval.reference]),
            {"confirm": "execute", "note": "Approved promotion"})
        self.assertEqual(response.status_code, 302)
        self.target.refresh_from_db()
        self.assertEqual(self.target.role_id, self.exec_role.pk)
        self.assertFalse(self.target.user.is_superuser)

    def test_dependencies_stale_approval_and_withdrawal(self):
        self.peer.manager = self.target
        self.peer.save(update_fields=["manager"])
        with self.assertRaises(EmployeeManagementError):
            request_change(self.hr.user, self.target, status="terminated")
        self.peer.manager = None
        self.peer.save(update_fields=["manager"])
        Department.objects.filter(pk=self.target.department_id).update(leader=self.target)
        with self.assertRaises(EmployeeManagementError):
            request_change(self.hr.user, self.target)
        Department.objects.filter(pk=self.target.department_id).update(leader=None)
        ticket = SupportTicket.objects.create(requester=self.peer.user, category="other", subject="Open",
            description="Test", queue=self.target.department, assignee=self.target)
        with self.assertRaises(EmployeeManagementError):
            request_change(self.hr.user, self.target)
        ticket.status = "closed"
        ticket.save(update_fields=["status"])
        approval = request_change(self.hr.user, self.target, status="terminated")
        approve(approval, self.reviewer.user)
        User.objects.filter(pk=self.target.user_id).update(session_generation=1)
        with self.assertRaises(EmployeeManagementError):
            execute_employee_access(self.admin, approval.pk, note="Stale")
        withdraw_employee_access(self.hr.user, approval.pk, note="Stale request")
        approval.refresh_from_db()
        self.assertEqual(approval.status, "cancelled")
        self.target.refresh_from_db()
        replacement = request_change(self.hr.user, self.target, status="terminated")
        approve(replacement, self.reviewer.user)
        self.assertEqual(execute_employee_access(self.admin, replacement.pk, note="Offboard").status, "terminated")

    def test_generic_or_tampered_approval_and_rollback_fail_closed(self):
        real = request_change(self.hr.user, self.target)
        generic = create_approval(requester_user=self.hr.user, requester_employee=self.hr, kind="employee_access",
            risk_level="high", title="Generic", reason="Test", target_type="employee_profile", target_id=self.target.employee_id,
            proposed_changes=real.proposed_changes, approver_department=self.reviewer.department)
        approve(generic, self.reviewer.user)
        with self.assertRaises(PermissionError):
            execute_employee_access(self.admin, generic.pk, note="No creation evidence")
        approve(real, self.reviewer.user)
        with patch("apps.internal_ops.employee_lifecycle.record_audit", side_effect=RuntimeError("Audit unavailable")):
            with self.assertRaises(RuntimeError):
                execute_employee_access(self.admin, real.pk, note="Rollback")
        self.target.refresh_from_db()
        real.refresh_from_db()
        self.assertEqual(self.target.status, "active")
        self.assertEqual(self.target.access_revision, 0)
        self.assertEqual(real.status, "approved")
        real.proposed_changes["desired_status"] = "terminated"
        real.save(update_fields=["proposed_changes"])
        with self.assertRaises(PermissionError):
            execute_employee_access(self.admin, real.pk, note="Tampered")
        withdraw_employee_access(self.hr.user, real.pk, note="Withdraw tampered request")

    def test_activity_scope_and_target_cannot_review(self):
        url = reverse("internal_ops:employee_activity", args=[self.target.employee_id])
        InternalAuditEvent.objects.create(actor=self.target, category="access", action="internal.dashboard.view",
            target_type="internal_workspace", target_id="internal", summary="RAW-PRIVATE-MARKER")
        self.client.force_login(self.peer.user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.target.user)
        response = self.client.get(url)
        self.assertContains(response, "Opened LumisPixel Internal")
        self.assertNotContains(response, "RAW-PRIVATE-MARKER")
        self.client.force_login(self.hr.user)
        self.assertEqual(self.client.get(url).status_code, 200)
        approval = request_change(self.admin, self.reviewer)
        with self.assertRaises(PermissionError):
            approve(approval, self.reviewer.user)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class EmployeeLifecycleConcurrencyTests(TransactionTestCase):
    def test_competing_executions_mutate_once(self):
        from .iw3_fixtures import assert_test_database
        assert_test_database()
        executive, _ = Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        engineering, _ = Department.objects.get_or_create(code="engineering", defaults={"name": "Engineering"})
        role = InternalRole.objects.create(name="Engineer", code="iw7c-race-role", department=engineering)
        target = make_staff("race-target", engineering, role)
        users = [User.objects.create_superuser(email=f"iw7c-race-{i}@example.invalid", password="Test1234!") for i in range(3)]
        approval = request_change(users[0], target)
        approve(approval, users[1])
        barrier = Barrier(2)

        def worker():
            try:
                barrier.wait(timeout=10)
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '10000ms'")
                execute_employee_access(users[2], approval.pk, note="Competing execution")
                return "success"
            except PermissionError:
                return "denied"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            self.assertEqual(sorted(f.result(timeout=20) for f in futures), ["denied", "success"])
        target.refresh_from_db()
        self.assertEqual(target.access_revision, 1)
        self.assertEqual(target.user.session_generation, 1)
        self.assertEqual(InternalAuditEvent.objects.filter(action="employee.access.executed",
            target_id=target.employee_id).count(), 1)

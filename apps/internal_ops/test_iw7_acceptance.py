"""IW7 Batch A: scoped read models, navigation, metrics and profile evidence."""
from hashlib import sha256

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import EmailDelivery, EmailSupersession
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()


class EmployeeExperienceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        hr = Department.objects.get(code="human-resources")
        engineering = Department.objects.get(code="engineering")
        hr_role = InternalRole.objects.create(name="People", code="iw7-hr", department=hr)
        role = InternalRole.objects.create(name="Engineer", code="iw7-eng", department=engineering)
        cls.hr = cls.make_employee("HR", hr, hr_role)
        cls.peer = cls.make_employee("PEER", engineering, role)
        cls.setup = cls.make_employee("SETUP", engineering, role, manager=cls.peer, password=None)
        cls.suspended = cls.make_employee("HIDDEN", engineering, role, status="suspended", manager=cls.peer)
        cls.invalid = cls.make_employee("INVALID", engineering, hr_role)
        cls.invited = cls.make_employee("INVITED", engineering, role, status="invited")
        cls.outsider = User.objects.create_user(email="iw7-outsider@example.com", password="Test1234!")
        cls.url = reverse("internal_ops:employees")
        cls.command = reverse("internal_ops:employee_command")

    @staticmethod
    def make_employee(code, dept, role, status="active", manager=None, password="Test1234!"):
        user = User.objects.create_user(email=f"iw7-{code.lower()}@example.com", password=password,
                                       first_name=code, last_name="Example", account_status=User.AccountStatus.ACTIVE,
                                       email_verified=True)
        return EmployeeProfile.objects.create(user=user, employee_id=f"IW7-{code}", department=dept,
                                              role=role, status=status, manager=manager)

    def login(self, employee):
        self.client.force_login(employee.user)

    def detail(self, employee, params=None):
        return self.client.get(reverse("internal_ops:employee_detail", args=[employee.employee_id]), params or {})

    def test_command_permissions_and_reconciling_metrics(self):
        self.assertEqual(self.client.get(self.command).status_code, 302)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.command).status_code, 403)
        self.login(self.peer)
        self.assertEqual(self.client.get(self.command).status_code, 403)
        self.login(self.hr)
        response = self.client.get(self.command)
        self.assertEqual(response.status_code, 200)
        metrics = {row["label"]: row for row in response.context["metrics"]}
        expected = {"Total employee records": 6, "Active employment": 4, "Access eligible": 3,
                    "Eligibility exceptions": 1, "Invited": 1, "Password setup required": 1,
                    "Suspended": 1, "On leave": 0, "Terminated": 0}
        for label, count in expected.items():
            self.assertEqual(metrics[label]["value"], count)
            self.assertEqual(len(self.client.get(metrics[label]["url"]).context["employees"]), count)
        self.assertEqual(sum(row["count"] for row in response.context["department_distribution"]), 4)

    def test_directory_scope_and_combined_filters(self):
        self.login(self.peer)
        response = self.client.get(self.url, {"status": "suspended", "onboarding": "setup_required", "access": "exception"})
        self.assertEqual({e.pk for e in response.context["employees"]}, {self.hr.pk, self.peer.pk, self.setup.pk})
        self.assertIsNone(response.context["setup_required_count"])
        self.assertNotContains(response, self.suspended.employee_id)
        self.assertEqual(self.client.get(self.url, {"manager": self.suspended.employee_id}).context["employees"], [])
        self.login(self.hr)
        response = self.client.get(self.url, {"q": "SETUP Example", "role": self.setup.role.code,
                                             "manager": self.peer.employee_id, "onboarding": "setup_required"})
        self.assertEqual([e.pk for e in response.context["employees"]], [self.setup.pk])
        response = self.client.get(self.url, {"sort": "employee_id_desc"})
        ids = [e.employee_id for e in response.context["employees"]]
        self.assertEqual(ids, sorted(ids, reverse=True))

    def test_scoped_profile_private_evidence_and_actions(self):
        self.login(self.peer)
        response = self.detail(self.hr)
        self.assertFalse(response.context["show_private_access"])
        self.assertIsNone(response.context["access_details"])
        self.assertIsNone(response.context["invitation_summary"])
        self.assertNotContains(response, "Onboarding evidence")
        self.assertEqual(self.detail(self.suspended).status_code, 404)
        response = self.detail(self.peer)
        self.assertEqual(response.context["direct_report_count"], 1)
        self.assertIn("storage.read", response.context["access_details"]["capabilities"])
        self.login(self.hr)
        response = self.detail(self.peer)
        self.assertEqual(response.context["direct_report_count"], 2)
        self.assertTrue(response.context["can_manage_target"])
        self.assertFalse(self.detail(self.hr).context["can_manage_target"])

    def test_current_invitation_evidence_is_safe(self):
        employee = self.setup
        scope = sha256(f"employee.invite:{employee.pk}".encode()).hexdigest()
        delivery = EmailDelivery.objects.create(
            idempotency_key="iw7-invite", event_key=f"employee.invite:{employee.pk}:test",
            subject="SECRET-SUBJECT", plain_body="SECRET-TOKEN", recipients=[employee.user.email],
            status=EmailDelivery.Status.SENT, supersession_scope=scope, lifecycle_kind="employee.invite",
            lifecycle_context={"employee_id": employee.pk, "user_id": str(employee.user_id), "setup": True},
            expires_at=timezone.now())
        EmailSupersession.objects.create(scope=scope, current=delivery)
        self.login(self.hr)
        response = self.detail(employee)
        self.assertEqual(response.context["invitation_summary"]["status"], "Sent")
        self.assertTrue(response.context["invitation_summary"]["validity_elapsed"])
        self.assertNotContains(response, "SECRET-TOKEN")
        self.assertNotContains(response, "SECRET-SUBJECT")
        self.assertFalse(response.context["access_details"]["password_configured"])
        EmailDelivery.objects.filter(pk=delivery.pk).update(recipients=["other@example.com"])
        self.assertIsNone(self.detail(employee).context["invitation_summary"])

    def test_audit_pagination_preserves_projection(self):
        InternalAuditEvent.objects.bulk_create([
            InternalAuditEvent(category="employee", action="employee.updated", target_type="employee_profile",
                               target_id=self.peer.employee_id, summary="SECRET-AUDIT", metadata={"raw": "SECRET-AUDIT"})
            for _ in range(31)])
        self.login(self.hr)
        response = self.detail(self.peer)
        self.assertEqual(len(response.context["audit_events"]), 30)
        self.assertNotContains(response, "SECRET-AUDIT")
        next_url = response.context["audit_navigation"]["next_url"]
        response = self.client.get(reverse("internal_ops:employee_detail", args=[self.peer.employee_id]) + next_url)
        self.assertEqual(len(response.context["audit_events"]), 1)
        self.login(self.peer)
        self.assertEqual(self.detail(self.peer).context["audit_events"], [])

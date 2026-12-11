"""IW2.4A: service-level provisioning security and hierarchy invariants."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .employee_services import EmployeeManagementError, create_employee, update_employee
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()


class EmployeeSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("human-resources", "executive", "engineering"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW24 {code}", code=f"iw24-{code}", department=dept)
            user = User.objects.create_user(email=f"iw24-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            cls.staff[code] = EmployeeProfile.objects.create(user=user, employee_id=f"IW24-{code}",
                department=dept, role=role, status=EmployeeProfile.Status.ACTIVE)

    def create(self, actor, **kwargs):
        target = self.staff["engineering"]
        payload = dict(actor_user=actor.user, actor_employee=actor, email="iw24-new@example.com",
            first_name="New", last_name="Employee", employee_id="IW24-NEW",
            department=target.department, role=target.role)
        payload.update(kwargs)
        return create_employee(**payload)

    def update(self, actor, target, **kwargs):
        payload = dict(employee=target, actor_user=actor.user, actor_employee=actor,
            first_name="Updated", last_name="Employee", title=target.title, department=target.department,
            role=target.role, manager=target.manager, status=target.status, hire_date=None, reason="Test")
        payload.update(kwargs)
        return update_employee(**payload)

    def test_direct_service_requires_employee_management_and_fresh_actor(self):
        engineer = self.staff["engineering"]
        hr = self.staff["human-resources"]
        with self.assertRaises(PermissionError):
            self.create(engineer)
        InternalRole.objects.filter(pk=hr.role_id).update(is_active=False)
        with self.assertRaises(PermissionError):
            self.create(hr)
        self.assertFalse(User.objects.filter(email="iw24-new@example.com").exists())

    def test_active_assignments_required_and_consistent(self):
        hr = self.staff["human-resources"]
        engineer = self.staff["engineering"]
        for changes in ({"role": None}, {"department": None}, {"role": hr.role}):
            with self.subTest(changes=changes), self.assertRaises(EmployeeManagementError):
                self.create(hr, **changes)
        InternalRole.objects.filter(pk=engineer.role_id).update(is_active=False)
        with self.assertRaises(EmployeeManagementError):
            self.create(hr)
        self.assertFalse(User.objects.filter(email="iw24-new@example.com").exists())

    def test_hr_cannot_assign_executive_department_or_create_hr_peer(self):
        hr = self.staff["human-resources"]
        executive = self.staff["executive"]
        for target in (hr, executive):
            with self.subTest(department=target.department_id), self.assertRaises(PermissionError):
                self.create(hr, department=target.department, role=target.role)
        self.assertFalse(EmployeeProfile.objects.filter(employee_id="IW24-NEW").exists())

    def test_no_self_edit_or_hr_modification_of_privileged_target(self):
        hr = self.staff["human-resources"]
        executive = self.staff["executive"]
        engineer = self.staff["engineering"]
        with self.assertRaises(EmployeeManagementError):
            self.update(hr, hr, department=executive.department, role=executive.role)
        with self.assertRaises(PermissionError):
            self.update(hr, executive, department=engineer.department, role=engineer.role)
        self.assertFalse(InternalAuditEvent.objects.filter(action="employee.updated").exists())

    def test_reporting_cycle_rejected_without_mutation(self):
        hr = self.staff["human-resources"]
        executive = self.staff["executive"]
        engineer = self.staff["engineering"]
        self.update(executive, engineer, manager=hr)
        self.update(executive, hr, manager=executive)
        # Build a longer chain from a new ordinary employee, then reject its
        # reverse link through the service.
        newcomer, _ = self.create(hr, manager=engineer)
        with self.assertRaises(EmployeeManagementError):
            self.update(executive, engineer, manager=newcomer)
        engineer.refresh_from_db()
        self.assertEqual(engineer.manager_id, hr.pk)

    @patch("apps.internal_ops.employee_views.send_employee_invitation")
    def test_protected_target_edit_and_resend_blocked_in_views(self, send):
        hr = self.staff["human-resources"]
        executive = self.staff["executive"]
        self.client.force_login(hr.user)
        detail = self.client.get(reverse("internal_ops:employee_detail", args=[executive.employee_id]))
        self.assertNotContains(detail, "Manage employee")
        self.assertEqual(self.client.get(reverse("internal_ops:employee_edit", args=[executive.employee_id])).status_code, 403)
        self.assertEqual(self.client.post(reverse("internal_ops:employee_resend_invitation", args=[executive.employee_id])).status_code, 403)
        send.assert_not_called()

    def test_hr_cannot_link_administrative_account(self):
        hr = self.staff["human-resources"]
        admin = User.objects.create_superuser(email="iw24-admin@example.com", password="test-pass-123")
        with self.assertRaises(PermissionError):
            self.create(hr, email=admin.email)
        self.assertFalse(EmployeeProfile.objects.filter(user=admin).exists())

    def test_active_update_cannot_drop_role(self):
        hr = self.staff["human-resources"]
        engineer = self.staff["engineering"]
        with self.assertRaises(EmployeeManagementError):
            self.update(hr, engineer, role=None)
        engineer.refresh_from_db()
        self.assertIsNotNone(engineer.role_id)

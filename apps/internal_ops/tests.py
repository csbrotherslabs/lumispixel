from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole


User = get_user_model()


class InternalWorkspaceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="employee@lumispixel.com",
            password="test-pass-123",
            first_name="Alex",
            account_status=User.AccountStatus.ACTIVE,
            email_verified=True,
        )
        self.department, _ = Department.objects.get_or_create(name="Customer Support", code="customer-support")
        self.role = InternalRole.objects.create(name="Support Specialist", code="support-specialist", department=self.department)
        self.employee = EmployeeProfile.objects.create(
            user=self.user,
            employee_id="LP-0001",
            title="Support Specialist",
            department=self.department,
            role=self.role,
            status=EmployeeProfile.Status.ACTIVE,
        )

    def test_active_employee_can_open_internal_workspace(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "LumisPixel Internal")
        self.assertContains(response, "Command Center")
        self.assertTrue(InternalAuditEvent.objects.filter(actor=self.employee, action="internal.dashboard.view").exists())

    def test_command_center_shows_operating_departments(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("internal_ops:dashboard"))
        expected = [
            "Human Resources", "Customer Support", "Engineering", "AI Operations", "Finance",
            "Sales", "Marketing", "Photography Operations", "Trust &amp; Safety", "Executive",
        ]
        for name in expected:
            self.assertContains(response, name)
        self.assertContains(response, "10")

    def test_command_center_shows_workspace_modules_and_activity_metric(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("internal_ops:dashboard"))
        for module in ["Customers", "Tickets", "Employees", "Reporting Center", "Audit", "System"]:
            self.assertContains(response, module)
        self.assertContains(response, f'href="{reverse("internal_ops:reporting")}" aria-label="Open Reporting Center"')
        for name in ("ai_operations", "storage_operations", "billing_operations", "automation_center"):
            self.assertNotContains(response, reverse(f"internal_ops:{name}"))
        self.assertContains(response, "Activity today")
        self.assertContains(response, "Workspace access")
        self.assertContains(response, "Access active")
        self.assertContains(response, "Internal access controls active")
        self.assertNotContains(response, '<strong class="li-stat-text">Operational</strong>')

    def test_superuser_without_employee_profile_can_open_internal_workspace(self):
        superuser = User.objects.create_superuser(email="admin@lumispixel.com", password="test-pass-123", first_name="Admin")
        self.client.force_login(superuser)
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Executive administration")
        self.assertContains(response, "Full internal workspace access")
        self.assertTrue(InternalAuditEvent.objects.filter(actor__isnull=True, action="internal.dashboard.view", metadata__superuser=True).exists())

    def test_non_employee_is_forbidden(self):
        outsider = User.objects.create_user(
            email="customer@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)

    def test_suspended_employee_is_forbidden(self):
        self.employee.status = EmployeeProfile.Status.SUSPENDED
        self.employee.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_employee_navigation_entry_is_visible(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("core:index")), "LumisPixel Internal")

    def test_superuser_navigation_entry_is_visible_without_employee_profile(self):
        superuser = User.objects.create_superuser(email="admin-nav@lumispixel.com", password="test-pass-123")
        self.client.force_login(superuser)
        self.assertContains(self.client.get(reverse("core:index")), "LumisPixel Internal")



    def test_role_revocation_denies_existing_session_without_new_dashboard_audit(self):
        self.client.force_login(self.user)
        url = reverse("internal_ops:dashboard")
        self.assertEqual(self.client.get(url).status_code, 200)
        before = InternalAuditEvent.objects.filter(action="internal.dashboard.view").count()
        InternalRole.objects.filter(pk=self.role.pk).update(is_active=False)
        for method in (self.client.get, self.client.head, self.client.post):
            self.assertEqual(method(url).status_code, 403)
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.dashboard.view").count(), before)

    def test_inactive_department_denies_workspace_entry(self):
        self.client.force_login(self.user)
        Department.objects.filter(pk=self.department.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)

    def test_missing_role_denies_workspace_entry(self):
        self.client.force_login(self.user)
        EmployeeProfile.objects.filter(pk=self.employee.pk).update(role=None)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)

    def test_missing_department_denies_workspace_entry(self):
        self.client.force_login(self.user)
        EmployeeProfile.objects.filter(pk=self.employee.pk).update(department=None)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)

    def test_mismatched_department_denies_workspace_entry(self):
        self.client.force_login(self.user)
        other = Department.objects.get(code="engineering")
        EmployeeProfile.objects.filter(pk=self.employee.pk).update(department=other)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)

    def test_company_wide_active_role_with_active_department_can_enter(self):
        self.client.force_login(self.user)
        InternalRole.objects.filter(pk=self.role.pk).update(department=None)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 200)

    def test_inactive_superuser_is_not_eligible_for_internal_entry(self):
        from .access import can_enter_internal
        admin = User.objects.create_superuser(email="inactive-admin@example.com", password="test-pass-123")
        admin.is_active = False
        self.assertFalse(can_enter_internal(admin))

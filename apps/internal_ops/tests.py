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
        url = reverse("internal_ops:dashboard")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["employee"], self.employee)
        self.assertFalse(response.context["is_internal_superuser"])

        # Batch E removed static access-status labels. Verify actual scoped
        # module destinations, the actor's identity and persisted activity.
        allowed = {
            "reporting": ("reporting", "Reporting Center"),
            "customers": ("customer_command", "Customers"),
            "tickets": ("tickets", "Tickets"),
            "employees": ("employees", "Employees"),
            "approvals": ("approvals", "Approvals"),
            "audit": ("audit", "Audit"),
            "system": ("system", "System"),
        }
        self.assertEqual({m["key"] for m in response.context["modules"]}, set(allowed))
        for route, label in allowed.values():
            self.assertContains(response, f'href="{reverse(f"internal_ops:{route}")}" aria-label="Open {label}"')
        for name in ("growth", "ai_operations", "storage_operations",
                     "infrastructure_economics", "billing_operations",
                     "automation_center", "iw13_overview"):
            self.assertNotContains(response, reverse(f"internal_ops:{name}"))
        self.assertContains(response, "Quick access")
        self.assertContains(response, "Support Specialist")
        self.assertContains(response, "Activity today")
        self.assertEqual(response.context["activity_today"], 1)
        self.assertFalse(response.context["activity_today_capped"])
        self.assertContains(response, "Opened LumisPixel Internal")
        self.assertTrue(InternalAuditEvent.objects.filter(
            actor=self.employee, action="internal.dashboard.view",
            metadata__user_id=str(self.user.pk), metadata__superuser=False,
        ).exists())
        self.assertNotContains(response, '<strong class="li-stat-text">Operational</strong>')

        self.assertFalse(response.context["show_governance_controls"])
        self.assertNotContains(response, "?view=governance")
        self.assertEqual(self.client.get(url, {"view": "governance"}).status_code, 403)
        self.assertFalse(InternalAuditEvent.objects.filter(
            action="internal.dashboard.view", actor=self.employee,
            metadata__section="governance",
        ).exists())

    def test_superuser_without_employee_profile_can_open_internal_workspace(self):
        from .navigation import MODULES

        superuser = User.objects.create_superuser(email="admin@lumispixel.com", password="test-pass-123", first_name="Admin")
        self.client.force_login(superuser)
        url = reverse("internal_ops:dashboard")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(EmployeeProfile.objects.filter(user=superuser).exists())
        self.assertIsNone(response.context["employee"])
        self.assertTrue(response.context["is_internal_superuser"])
        self.assertContains(response, "Administrator")
        self.assertEqual(
            {m["key"] for m in response.context["modules"]},
            {module.key for module in MODULES if module.key != "dashboard"},
        )
        for module in MODULES:
            if module.key != "dashboard":
                self.assertContains(response, f'href="{reverse(f"internal_ops:{module.route}")}"')
        self.assertTrue(response.context["show_governance_controls"])
        self.assertContains(response, f'href="{url}?view=governance"')
        self.assertTrue(InternalAuditEvent.objects.filter(
            actor__isnull=True, action="internal.dashboard.view",
            metadata__user_id=str(superuser.pk), metadata__superuser=True,
        ).exists())
        self.assertEqual(self.client.get(url, {"view": "governance"}).status_code, 200)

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

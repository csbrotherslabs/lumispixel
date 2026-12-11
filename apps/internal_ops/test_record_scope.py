"""Record scope contracts for personnel and system operations."""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole, SystemAlert

User = get_user_model()


class RecordScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("customer-support", "engineering", "human-resources", "marketing", "executive"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW23C {code}", code=f"iw23c-{code}", department=dept)
            user = User.objects.create_user(email=f"iw23c-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            profile = EmployeeProfile.objects.create(user=user, employee_id=f"IW23C-{code}", department=dept,
                role=role, status=EmployeeProfile.Status.ACTIVE, hire_date=date(2001, 2, 3),
                last_internal_access_at=timezone.now())
            cls.staff[code] = (user, profile)
        user = User.objects.create_user(email="iw23c-suspended@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        manager = cls.staff["engineering"][1]
        cls.suspended = EmployeeProfile.objects.create(user=user, employee_id="IW23C-SUSPENDED",
            status=EmployeeProfile.Status.SUSPENDED, department=manager.department, role=manager.role, manager=manager)
        cls.admin = User.objects.create_superuser(email="iw23c-admin@example.com", password="test-pass-123")
        cls.alerts = {}
        for prefix in ("support", "platform", "unknown"):
            cls.alerts[prefix] = SystemAlert.objects.create(key=f"{prefix}.iw23c", component=prefix,
                title=f"IW23C {prefix} alert marker", message=f"{prefix} restricted marker")
        cls.employee_audit = InternalAuditEvent.objects.create(category="employee", action="employee.updated",
            target_type="employee_profile", target_id=cls.suspended.employee_id, summary="IW23C personnel audit marker")
        cls.system_audit = InternalAuditEvent.objects.create(category="system", action="internal.system.alert.resolve",
            target_type="system_alert", target_id=str(cls.alerts["platform"].pk), summary="IW23C platform audit marker",
            metadata={"alert_key": cls.alerts["platform"].key})

    def login(self, code):
        self.client.force_login(self.staff[code][0])

    def test_ordinary_directory_excludes_inactive_and_private_peer_fields(self):
        self.login("engineering")
        response = self.client.get(reverse("internal_ops:employees"))
        self.assertContains(response, self.staff["human-resources"][0].email)
        self.assertNotContains(response, self.suspended.user.email)
        self.assertEqual(response.context["total_count"], 5)
        self.assertIsNone(response.context["suspended_count"])
        response = self.client.get(reverse("internal_ops:employees"), {"q": self.suspended.employee_id})
        self.assertEqual(response.context["employees"], [])
        self.assertEqual(self.client.get(reverse("internal_ops:employee_detail", args=[self.suspended.employee_id])).status_code, 404)
        peer = self.staff["human-resources"][1]
        response = self.client.get(reverse("internal_ops:employee_detail", args=[peer.employee_id]))
        self.assertNotContains(response, "Hire date")
        self.assertNotContains(response, "Last internal access")
        self.assertFalse(response.context["show_private_access"])

    def test_self_and_hr_retain_private_fields_and_hr_can_view_inactive(self):
        self.login("engineering")
        own = self.staff["engineering"][1]
        response = self.client.get(reverse("internal_ops:employee_detail", args=[own.employee_id]))
        self.assertContains(response, "Hire date")
        self.assertContains(response, "Last internal access")
        self.assertNotContains(response, self.suspended.employee_id)
        self.login("human-resources")
        response = self.client.get(reverse("internal_ops:employees"))
        self.assertContains(response, self.suspended.user.email)
        self.assertEqual(response.context["suspended_count"], 1)
        response = self.client.get(reverse("internal_ops:employee_detail", args=[self.suspended.employee_id]))
        self.assertContains(response, "Hire date")
        self.assertContains(response, "Updated employee")
        self.assertNotContains(response, self.employee_audit.summary)

    def test_system_alerts_counts_and_navigation_are_scoped(self):
        for code, expected in (("customer-support", {"support"}), ("engineering", {"platform"}),
                               ("executive", set(self.alerts))):
            self.login(code)
            response = self.client.get(reverse("internal_ops:system"))
            self.assertEqual(response.context["open_count"], len(expected))
            self.assertEqual({alert["pk"] for alert in response.context["alerts"]},
                             {self.alerts[k].pk for k in expected})
        self.login("marketing")
        self.assertNotContains(self.client.get(reverse("internal_ops:dashboard")), reverse("internal_ops:system"))
        self.assertEqual(self.client.get(reverse("internal_ops:system")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("internal_ops:system")).context["open_count"], 3)

    @patch("apps.internal_ops.system_views.run_system_monitoring")
    def test_engineering_check_results_do_not_expose_support_or_automation(self, run):
        run.return_value = [{"key": f"{key}.test", "label": key, "healthy": True}
                            for key in ("platform", "support", "automation")]
        self.login("engineering")
        response = self.client.post(reverse("internal_ops:system"), {"action": "run_checks"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([check["key"] for check in response.context["checks"]], ["platform.test"])
        run.assert_called_once()

    def test_employee_and_system_audits_are_scoped_in_dashboard_detail_and_export(self):
        self.login("customer-support")
        for route in ("dashboard", "audit"):
            response = self.client.get(reverse(f"internal_ops:{route}"))
            for event in (self.employee_audit, self.system_audit):
                self.assertNotContains(response, event.summary)
        for event in (self.employee_audit, self.system_audit):
            self.assertEqual(self.client.get(reverse("internal_ops:audit_detail", args=[event.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("internal_ops:audit_export"), {"reason": "Denied"}).status_code, 403)
        self.login("human-resources")
        self.assertContains(self.client.get(reverse("internal_ops:audit_detail", args=[self.employee_audit.pk])),
                            "Updated employee")
        self.login("engineering")
        self.assertContains(self.client.get(reverse("internal_ops:audit_detail", args=[self.system_audit.pk])),
                            "Resolved system alert")

    def test_inactive_role_excluded_from_directory(self):
        peer = self.staff["marketing"][1]
        InternalRole.objects.filter(pk=peer.role_id).update(is_active=False)
        self.login("engineering")
        self.assertNotContains(self.client.get(reverse("internal_ops:employees")), peer.user.email)
        self.assertEqual(self.client.get(reverse("internal_ops:employee_detail", args=[peer.employee_id])).status_code, 404)

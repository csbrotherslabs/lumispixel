"""IW2 capability contracts: no implicit grants or stale role access."""
from django.contrib.auth import get_user_model
from django.test import TestCase

from .access import Capability, has_capability
from .models import Department, EmployeeProfile, InternalRole

User = get_user_model()


class InternalCapabilityTests(TestCase):
    def setUp(self):
        self.department = Department.objects.get(code="engineering")
        self.role = InternalRole.objects.create(name="IW2 Engineer", code="iw2-cap-engineer", department=self.department)
        self.user = User.objects.create_user(email="iw2-cap@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.profile = EmployeeProfile.objects.create(user=self.user, employee_id="IW2-CAP",
            department=self.department, role=self.role, status=EmployeeProfile.Status.ACTIVE)
        self.admin = User.objects.create_superuser(email="iw2-admin@example.com", password="test-pass-123")

    def test_engineering_grants_and_default_denial(self):
        for cap in Capability:
            with self.subTest(capability=cap):
                self.assertEqual(has_capability(self.user, cap, self.profile),
                    cap in {Capability.SYSTEM_RUN_CHECKS, Capability.SYSTEM_ALERT_PLATFORM, Capability.STORAGE_READ,
                        Capability.SYSTEM_INCIDENT_READ, Capability.SYSTEM_INCIDENT_MANAGE,
                        Capability.SYSTEM_INCIDENT_ASSIGN, Capability.SYSTEM_INCIDENT_RESOLVE,
                        Capability.SYSTEM_MAINTENANCE_MANAGE, Capability.REPORTING_READ, Capability.REPORTING_GENERATE})
        self.assertFalse(has_capability(self.user, "unknown", self.profile))

    def test_executive_role_does_not_grant_automation_or_email_access(self):
        self.role.is_executive = True
        self.role.save(update_fields=["is_executive"])
        self.assertTrue(has_capability(self.user, Capability.EMPLOYEE_MANAGE, self.profile))
        self.assertTrue(has_capability(self.user, Capability.SUPPORT_MANAGE, self.profile))
        for cap in (Capability.AUTOMATION_READ, Capability.AUTOMATION_RETRY,
                    Capability.EMAIL_READ, Capability.EMAIL_MANAGE):
            self.assertFalse(has_capability(self.user, cap, self.profile))

    def test_active_admin_has_known_capabilities_only(self):
        for cap in Capability:
            self.assertTrue(has_capability(self.admin, cap))
        self.assertFalse(has_capability(self.admin, "unknown"))
        self.admin.is_active = False
        self.assertFalse(has_capability(self.admin, Capability.EMAIL_MANAGE))

    def test_inactive_role_or_mismatched_actor_denies_grant(self):
        self.role.is_active = False
        self.role.save(update_fields=["is_active"])
        self.assertFalse(has_capability(self.user, Capability.SYSTEM_RUN_CHECKS, self.profile))
        self.role.is_active = True
        self.role.save(update_fields=["is_active"])
        outsider = User.objects.create_user(email="iw2-outsider@example.com", password="test-pass-123")
        self.assertFalse(has_capability(outsider, Capability.SYSTEM_RUN_CHECKS, self.profile))


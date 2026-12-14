from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.notifications.lifecycle import purge_sensitive_payloads
from apps.notifications.models import EmailDelivery
from apps.notifications.payload_crypto import decrypt_payload
from .employee_services import EmployeeManagementError, create_employee, send_employee_invitation
from .models import Department, EmployeeProfile, InternalRole

User = get_user_model()


@override_settings(PUBLIC_BASE_URL="https://lumispixel.example", EMAIL_PAYLOAD_KEYS=Fernet.generate_key().decode())
class EmployeeSetupTests(TestCase):
    def setUp(self):
        self.department = Department.objects.get(code="engineering")
        self.role = InternalRole.objects.create(name="Setup Operator", code="iw24b-setup", department=self.department)
        self.user = User.objects.create_user(email="iw24b-setup@example.com", password=None,
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.employee = EmployeeProfile.objects.create(user=self.user, employee_id="IW24B-SETUP",
            department=self.department, role=self.role, status=EmployeeProfile.Status.ACTIVE)
        self.password = "New-employee-password-841!"

    def issue(self):
        row = send_employee_invitation(None, self.employee)
        plain = decrypt_payload(row)[1]
        url = urlsplit(next(line.split(": ", 1)[1] for line in plain.splitlines()
                            if line.startswith("Set your password: "))).path
        EmailDelivery.objects.filter(pk=row.pk).update(status=EmailDelivery.Status.SENT, sent_at=timezone.now())
        row.refresh_from_db()
        return row, url

    def submit(self, url):
        return self.client.post(url, {"new_password1": self.password, "new_password2": self.password})

    def assert_invalid(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["validlink"])
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())

    def test_setup_survives_payload_purge_and_is_single_use(self):
        row, url = self.issue()
        purge_sensitive_payloads()
        row.refresh_from_db()
        self.assertEqual(row.lifecycle_context, {})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.submit(response.url).status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.password))
        self.employee.refresh_from_db()
        self.assertIsNotNone(self.employee.password_setup_completed_at)
        self.assertIsNone(self.employee.onboarding_acknowledged_at)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertFalse(self.client.get(url).context["validlink"])

    def test_resend_invalidates_previously_sent_setup_url(self):
        _, first = self.issue()
        _, second = self.issue()
        self.assert_invalid(first)
        self.assertEqual(self.client.get(second).status_code, 302)

    def test_revocation_between_get_and_post_blocks_password_write(self):
        _, url = self.issue()
        form_url = self.client.get(url).url
        InternalRole.objects.filter(pk=self.role.pk).update(is_active=False)
        response = self.submit(form_url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["validlink"])
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())

    def test_expired_delivery_and_changed_assignment_block_setup(self):
        row, url = self.issue()
        EmailDelivery.objects.filter(pk=row.pk).update(expires_at=timezone.now())
        self.assert_invalid(url)
        _, url = self.issue()
        self.employee.title = "Changed assignment"
        self.employee.save(update_fields=["title", "updated_at"])
        self.assert_invalid(url)

    def test_general_recovery_cannot_redeem_legacy_or_new_setup_token(self):
        _, url = self.issue()
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        for token in (default_token_generator.make_token(self.user), url.rstrip("/").rsplit("/", 1)[1]):
            self.assert_invalid(reverse("accounts:password-reset-confirm", kwargs={"uidb64": uid, "token": token}))
        self.assert_invalid(reverse("accounts:employee-setup-confirm", kwargs={"uidb64": uid,
            "token": default_token_generator.make_token(self.user)}))

    def test_existing_unverified_or_unusable_account_not_linked(self):
        admin = User.objects.create_superuser(email="iw24b-admin@example.com", password="test-pass-123")
        for email, password, verified in (("iw24b-unverified@example.com", "test-pass-123", False),
                                          ("iw24b-unusable@example.com", None, True)):
            target = User.objects.create_user(email=email, password=password,
                account_status=User.AccountStatus.ACTIVE, email_verified=verified)
            with self.assertRaises(EmployeeManagementError):
                create_employee(actor_user=admin, actor_employee=None, email=email,
                    first_name="Test", last_name="User", employee_id="IW24B-LINK",
                    department=self.department, role=self.role)
            self.assertFalse(EmployeeProfile.objects.filter(user=target).exists())

    def test_delegated_django_staff_cannot_manage_account_credentials(self):
        from django.contrib.auth.models import Permission
        staff = User.objects.create_user(email="iw24b-staff@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        # Simulate a legacy or explicitly delegated Django staff account in the
        # isolated test database; normal create_user must continue to reject it.
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        staff.refresh_from_db()
        staff.user_permissions.add(Permission.objects.get(content_type__app_label="accounts", codename="change_user"))
        self.assertTrue(staff.is_staff)
        self.assertFalse(staff.is_superuser)
        self.assertTrue(staff.has_perm("accounts.change_user"))
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("admin:accounts_user_change", args=[self.user.pk])).status_code, 403)

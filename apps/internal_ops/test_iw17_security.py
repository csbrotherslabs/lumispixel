"""IW17 independent authorization regression matrix.

Expected grants are deliberately literal; deriving them from access.py would
allow an accidental privilege expansion to change both actual and expected.
Run only with config.settings_test and synthetic fixtures.
"""
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase
from django.urls import reverse

from .access import Capability, can_enter_internal, fresh_capability_actor, has_capability
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole
from .urls import urlpatterns

User = get_user_model()
REPORT = {"reporting.read", "reporting.generate"}
CUSTOMER = {"customer.read", "customer.notes_read", "customer.notes_write",
            "customer.lifecycle_request", "customer.segments_read", "photographer.read"}
SYSTEM = {"system.run_checks", "system.incident.read", "system.incident.manage",
          "system.incident.assign", "system.incident.resolve", "system.maintenance.manage"}
FINANCE = {"ai.read", "billing.read", "finance.platform.read",
           "finance.photographer.aggregate_read", "infrastructure.cost.read"}
EXECUTIVE_ROLE = (CUSTOMER | SYSTEM | FINANCE | {
    "employee.manage", "employee.assign_executive", "support.manage",
    "system.alert.any", "customer.private_read", "customer.security_read",
    "storage.read", "approval.read_all", "audit.export",
})
EXPECTED = {
    "customer-support": CUSTOMER | REPORT | {"support.manage", "system.alert.support", "iw13.safety.refer"},
    "ai-operations": REPORT | {"ai.read", "storage.read"},
    "engineering": SYSTEM | REPORT | {"system.alert.platform", "storage.read"},
    "finance": FINANCE | REPORT,
    "human-resources": {"employee.manage"},
    "marketing": set(),
    "executive": (EXECUTIVE_ROLE - {"support.manage"}) | REPORT | {"growth.read", "iw13.remediation.review"},
    "trust-safety": REPORT | {
        "iw13.security.read", "iw13.security.manage", "iw13.safety.read", "iw13.safety.manage",
        "iw13.privacy.read", "iw13.privacy.manage", "iw13.compliance.read", "iw13.compliance.manage",
        "iw13.evidence.read", "iw13.evidence.link", "iw13.remediation.request",
    },
}
ADMIN_ONLY = {
    "automation.read", "automation.retry", "email.read", "email.manage",
    "reporting.export", "reporting.schedule.manage", "reporting.distribution.manage",
    "reporting.recovery.manage", "customer.lifecycle_execute", "customer.verification_assist",
    "iw13.case.assign",
}
# Explicitly enumerate the entire capability vocabulary through the independent
# grants and superuser-only set, so an added capability requires review.
KNOWN = set().union(*EXPECTED.values(), EXECUTIVE_ROLE, ADMIN_ONLY)
NON_LOGIN_STATES = (
    User.AccountStatus.SUSPENDED, User.AccountStatus.DEACTIVATED,
    User.AccountStatus.SCHEDULED_FOR_DELETION,
)


class EnterpriseAuthorizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actors = {}
        for code in EXPECTED:
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(
                name=f"IW17 {code}", code=f"iw17-{code}", department=department)
            user = User.objects.create_user(
                email=f"iw17-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            profile = EmployeeProfile.objects.create(
                user=user, employee_id=f"IW17-{code}", department=department,
                role=role, status=EmployeeProfile.Status.ACTIVE)
            cls.actors[code] = (user, profile)
        cls.admin = User.objects.create_superuser(
            email="iw17-admin@example.com", password="test-pass-123")
        cls.outsider = User.objects.create_user(
            email="iw17-outsider@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.approval = ApprovalRequest.objects.create(
            requester_user=cls.actors["finance"][0], requester=cls.actors["finance"][1],
            approver_department=cls.actors["finance"][1].department,
            kind=ApprovalRequest.Kind.OTHER, title="IW17 private approval",
            reason="IW17 private reason")

    def test_exact_capability_vocabulary_and_department_matrix(self):
        self.assertEqual({cap.value for cap in Capability}, KNOWN)
        for code, (user, profile) in self.actors.items():
            with self.subTest(department=code):
                self.assertTrue(can_enter_internal(user, profile))
                self.assertEqual(
                    {cap.value for cap in Capability if has_capability(user, cap, profile)},
                    EXPECTED[code])
                self.assertFalse(has_capability(user, "iw17.unknown", profile))
        self.assertEqual({cap.value for cap in Capability if has_capability(self.admin, cap)}, KNOWN)
        self.assertFalse(has_capability(self.admin, "iw17.unknown"))
        self.assertFalse(any(has_capability(self.outsider, cap) for cap in Capability))

    def test_executive_role_does_not_expand_superuser_only_permissions(self):
        for code, (user, profile) in self.actors.items():
            with self.subTest(department=code):
                profile.role.is_executive = True
                profile.role.save(update_fields=["is_executive"])
                self.assertEqual(
                    {cap.value for cap in Capability if has_capability(user, cap, profile)},
                    EXPECTED[code] | EXECUTIVE_ROLE)
                self.assertFalse(any(has_capability(user, cap, profile) for cap in ADMIN_ONLY))

    def test_fresh_identity_rejects_revoked_role_and_mismatched_profile(self):
        actor, profile = self.actors["engineering"]
        self.assertEqual(fresh_capability_actor(actor, Capability.STORAGE_READ).pk, actor.pk)
        self.assertFalse(has_capability(self.outsider, Capability.STORAGE_READ, profile))
        InternalRole.objects.filter(pk=profile.role_id).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            fresh_capability_actor(actor, Capability.STORAGE_READ)
        self.client.force_login(actor)
        self.assertEqual(self.client.get(reverse("internal_ops:storage_operations")).status_code, 403)

    def test_non_login_lifecycle_states_deny_every_capability_even_for_admin(self):
        for status in NON_LOGIN_STATES:
            with self.subTest(status=status):
                # Intentionally inconsistent legacy data: do not rely on
                # synchronized is_active=False to enforce lifecycle eligibility.
                User.objects.filter(pk=self.admin.pk).update(account_status=status, is_active=True)
                current = User.objects.get(pk=self.admin.pk)
                self.assertFalse(can_enter_internal(current))
                self.assertFalse(any(has_capability(current, cap) for cap in Capability))
                with self.assertRaises(PermissionDenied):
                    fresh_capability_actor(self.admin, Capability.AUDIT_EXPORT)
        # Preserve the existing restricted-account can_login semantics;
        # stricter domain-specific active/verified checks still apply.
        User.objects.filter(pk=self.admin.pk).update(account_status=User.AccountStatus.RESTRICTED)
        self.assertTrue(can_enter_internal(User.objects.get(pk=self.admin.pk)))

    def _urls(self):
        # Exercise every registered internal HTTP route, not a handpicked
        # navigation subset. Unknown converters intentionally fail the gate.
        names = set()
        for pattern in urlpatterns:
            self.assertNotIn(pattern.name, names)
            names.add(pattern.name)
            kwargs = {}
            for name, converter in pattern.pattern.converters.items():
                kind = converter.__class__.__name__
                if kind == "UUIDConverter":
                    kwargs[name] = self.outsider.pk if name == "user_id" else UUID(int=1)
                elif kind == "IntConverter":
                    kwargs[name] = 1
                elif kind in ("StringConverter", "SlugConverter"):
                    kwargs[name] = self.approval.reference if name == "reference" else "iw17-denied"
                else:
                    self.fail(f"Review unclassified route converter: {pattern.name}/{kind}")
            yield pattern.name, reverse(f"internal_ops:{pattern.name}", kwargs=kwargs)
        self.assertGreaterEqual(len(names), 75)

    def _assert_entry_denial(self, client, anonymous=False):
        before = InternalAuditEvent.objects.count()
        for name, url in self._urls():
            for method in ("get", "post"):
                with self.subTest(route=name, method=method, anonymous=anonymous):
                    response = getattr(client, method)(url)
                    if name == "report_download":
                        # Artifact route intentionally conceals identity and
                        # record scope on GET; POST is not supported.
                        expected = 404 if method == "get" else 405
                    elif anonymous:
                        expected = 302
                    else:
                        expected = 403
                    self.assertEqual(response.status_code, expected)
                    if expected == 302:
                        self.assertTrue(response.url.startswith(reverse("accounts:login") + "?"))
        self.approval.refresh_from_db()
        self.assertEqual(self.approval.status, ApprovalRequest.Status.PENDING)
        self.assertEqual(InternalAuditEvent.objects.count(), before)

    def test_anonymous_and_customer_cannot_enter_any_registered_internal_route(self):
        self._assert_entry_denial(Client(), anonymous=True)
        self.client.force_login(self.outsider)
        self._assert_entry_denial(self.client)

    def test_existing_superuser_session_loses_all_routes_when_lifecycle_disallows_login(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 200)
        User.objects.filter(pk=self.admin.pk).update(
            account_status=User.AccountStatus.SUSPENDED, is_active=True)
        self._assert_entry_denial(self.client)

    def test_governed_mutations_require_csrf_and_correct_http_method(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        before = InternalAuditEvent.objects.count()
        for name, kwargs in (
            ("audit_export", {}), ("request_ai_credit_grant", {}),
            ("request_plan_override", {}), ("automation_retry", {"job_id": 1}),
            ("employee_access_execute", {"reference": self.approval.reference}),
            ("customer_lifecycle_execute", {"reference": self.approval.reference}),
        ):
            with self.subTest(route=name):
                url = reverse(f"internal_ops:{name}", kwargs=kwargs)
                self.assertEqual(client.get(url).status_code, 405)
                self.assertEqual(client.post(url, {"reason": "IW17 denied"}).status_code, 403)
        self.approval.refresh_from_db()
        self.assertEqual(self.approval.status, ApprovalRequest.Status.PENDING)
        self.assertEqual(InternalAuditEvent.objects.count(), before)

    def test_approval_search_treats_untrusted_input_as_data_and_preserves_scope(self):
        self.client.force_login(self.actors["finance"][0])
        url = reverse("internal_ops:approvals")
        self.assertContains(self.client.get(url, {"q": self.approval.reference}), self.approval.reference)
        for query in ("' OR 1=1 --", "<script>iw17-search-marker</script>"):
            with self.subTest(query=query):
                response = self.client.get(url, {"q": query})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.context["approvals"]), [])
                self.assertNotContains(response, "<script>iw17-search-marker</script>")
        self.client.force_login(self.actors["engineering"][0])
        response = self.client.get(url, {"q": self.approval.reference})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["approvals"]), [])

    def test_approval_content_is_escaped_for_authorized_reader(self):
        marker = "<script>iw17-stored-marker</script>"
        ApprovalRequest.objects.filter(pk=self.approval.pk).update(title=marker)
        self.client.force_login(self.actors["finance"][0])
        response = self.client.get(reverse("internal_ops:approval_detail", args=[self.approval.reference]))
        self.assertContains(response, "&lt;script&gt;iw17-stored-marker&lt;/script&gt;")
        self.assertNotContains(response, marker)

"""IW16 governance controls: fresh identity, limited configuration and safe access."""
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse

from .enterprise_controls import CONTROL_GROUPS, configured_state, enterprise_controls
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole


class ControlStateTests(SimpleTestCase):
    def test_exact_boolean_states(self):
        self.assertEqual(configured_state(True), "Configured on")
        self.assertEqual(configured_state(False), "Configured off")
        for value in (None, 1, 0, "true", "false", [], {}):
            self.assertEqual(configured_state(value), "Not established")

    def test_unique_explicit_allowlist(self):
        keys = [key for _, entries in CONTROL_GROUPS for _, key in entries]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("SUPPORT_REQUIRE_SIGNED_MUTATIONS", keys)
        self.assertIn("EMAIL_BREVO_PRODUCTION_ENABLED", keys)
        self.assertNotIn("BREVO_API_KEY", keys)


class EnterpriseControlsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="iw16c-admin@example.invalid")
        cls.customer = User.objects.create_user(email="iw16c-customer@example.invalid")
        department = Department.objects.get(code="executive")
        role = InternalRole.objects.create(name="IW16C executive", code="iw16c-executive",
                                           department=department, is_executive=True)
        cls.executive = User.objects.create_user(email="iw16c-executive@example.invalid",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        EmployeeProfile.objects.create(user=cls.executive, employee_id="IW16C-EXEC",
            department=department, role=role, status="active")

    @override_settings(IW5_AGGREGATION_ENABLED=True, IW11_MONITORING_ENABLED=False,
                       EMAIL_BREVO_PRODUCTION_ENABLED="PRIVATE INVALID VALUE",
                       BREVO_API_KEY="PRIVATE PROVIDER SECRET")
    def test_projection_only_reads_allowlisted_boolean_settings(self):
        groups = enterprise_controls(self.admin)
        rows = {row["label"]: row["state"] for g in groups for row in g["rows"]}
        self.assertEqual(rows["Command Center aggregation"], "Configured on")
        self.assertEqual(rows["Periodic service monitoring"], "Configured off")
        self.assertEqual(rows["Brevo production transport permission"], "Not established")
        self.assertNotIn("PRIVATE", repr(groups))
        self.assertTrue(all(set(row) == {"label", "state"} for g in groups for row in g["rows"]))
        allowed = {key for _, entries in CONTROL_GROUPS for _, key in entries}
        class RestrictedSettings:
            def __getattr__(self, name):
                if name not in allowed:
                    raise AssertionError(f"Unexpected setting access: {name}")
                return False
        with patch("apps.internal_ops.enterprise_controls.settings", RestrictedSettings()):
            self.assertTrue(enterprise_controls(self.admin))

    def test_stale_or_ineligible_identity_denied_before_settings_read(self):
        User = get_user_model()
        for field, value in (("is_superuser", False), ("is_active", False),
                             ("email_verified", False), ("required_password_reset", True)):
            with self.subTest(field=field):
                original = getattr(self.admin, field)
                User.objects.filter(pk=self.admin.pk).update(**{field: value})
                try:
                    with patch("apps.internal_ops.enterprise_controls.configured_state",
                               side_effect=AssertionError("Configuration read before authorization")):
                        with self.assertRaises(PermissionDenied):
                            enterprise_controls(self.admin)
                finally:
                    User.objects.filter(pk=self.admin.pk).update(**{field: original})
        for actor in (self.executive, self.customer, SimpleNamespace(is_authenticated=False)):
            with self.assertRaises(PermissionDenied):
                enterprise_controls(actor)

    def test_direct_access_and_navigation_do_not_grant_executive_access(self):
        url = reverse("internal_ops:dashboard")
        self.client.force_login(self.executive)
        self.assertNotContains(self.client.get(url), "?view=governance")
        before = InternalAuditEvent.objects.filter(metadata__section="governance").count()
        self.assertEqual(self.client.get(url, {"view": "governance"}).status_code, 403)
        self.assertEqual(InternalAuditEvent.objects.filter(metadata__section="governance").count(), before)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url, {"view": "governance"}).status_code, 403)

    def test_admin_get_only_no_domain_queries_or_activation(self):
        url = reverse("internal_ops:dashboard")
        self.client.force_login(self.admin)
        with patch("apps.internal_ops.views.dashboard_intelligence", side_effect=AssertionError("Snapshot read")), \
             patch("apps.internal_ops.views.operational_priorities", side_effect=AssertionError("Priority read")):
            response = self.client.get(url, {"view": "governance"})
        self.assertContains(response, "Activation review required")
        self.assertContains(response, "No controls can be changed here.")
        self.assertContains(response, reverse("internal_ops:approvals"))
        self.assertContains(response, reverse("internal_ops:iw13_overview"))
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))
        event = InternalAuditEvent.objects.filter(action="internal.dashboard.view", metadata__section="governance").latest("pk")
        self.assertEqual(event.metadata["user_id"], str(self.admin.pk))
        self.assertEqual(set(event.metadata), {"user_id", "superuser", "section"})
        self.assertEqual(self.client.post(url + "?view=governance").status_code, 405)
        self.assertEqual(InternalAuditEvent.objects.filter(metadata__section="governance").count(), 1)
        self.assertContains(self.client.get(url), "?view=governance")
        self.assertContains(self.client.get(url, {"view": "priorities"}), "?view=governance")


    def test_iw16_command_center_presentation_contract(self):
        url = reverse("internal_ops:dashboard")
        self.client.force_login(self.admin)
        for query, heading in (({}, "Executive Command Center"),
                               ({"view": "priorities"}, "Operational priorities"),
                               ({"view": "governance"}, "Governance controls")):
            with self.subTest(query=query):
                response = self.client.get(url, query)
                self.assertContains(response, f"<h1>{heading}</h1>", count=1)
                self.assertContains(response, 'class="iw16-hero-copy"', count=1)
                nav = response.content.decode().split('aria-label="Command Center sections">', 1)[1].split("</nav>", 1)[0]
                self.assertEqual(nav.count('aria-current="page"'), 1)
                self.assertEqual(nav.count("lp-button--md"), 3)
                self.assertEqual(nav.count("lp-button--ghost"), 2)
                self.assertNotContains(response, "Internal access controls active")
        response = self.client.get(url, {"view": "governance"})
        register = response.content.decode().split('<div class="iw16-priority-grid">', 1)[1].split("</main>", 1)[0]
        self.assertEqual(register.count('class="lp-badge lp-badge--neutral"'), 17)
        self.assertContains(self.client.get(url, {"view": "priorities", "scope": "mine"}),
                            "<h2>No matching operational priorities</h2>")
        self.client.force_login(self.executive)
        self.assertNotContains(self.client.get(url, {"view": "priorities"}), "?view=governance")

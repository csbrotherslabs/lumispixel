from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .models import Department, EmployeeProfile, InternalRole
from .resource_contracts import RESOURCE_CONTRACTS, ResourceReading, contract_rows


class ResourceContractTests(SimpleTestCase):
    def test_contract_keys_unique_and_explicit(self):
        self.assertTrue(all(k == c.key and c.version == 1 and c.source and c.basis
                            for k, c in RESOURCE_CONTRACTS.items()))
        self.assertEqual(RESOURCE_CONTRACTS["storage.physical_bytes"].availability, "pending")
        self.assertEqual(RESOURCE_CONTRACTS["cost.collections"].availability, "pending")

    def test_unavailable_and_exact_provenance(self):
        ResourceReading("cost.storage", None, "unavailable", "unavailable")
        ResourceReading("cost.storage", Decimal("1.25"), "current", "provider_reported", "USD", "bill-1")
        ResourceReading("cost.storage", Decimal("1.25"), "partial", "estimated", "USD", "rate-1")
        for args in (
            ("cost.storage", 0, "unavailable", "unavailable"),
            ("cost.collections", 10, "current", "estimated", "USD", "catalog"),
            ("cost.profitability", 10, "current", "estimated", "USD", "estimate"),
            ("cost.allocation", 10, "current", "provider_reported", "USD", "bill"),
            ("cost.storage", 1.25, "current", "estimated", "USD", "rate-1"),
            ("cost.storage", 1, "current", "measured", "USD", "bill-1"),
            ("cost.storage", 1, "current", "estimated", "", "rate-1"),
            ("cost.storage", 1, "current", "estimated", "USD", ""),
            ("storage.logical_bytes", Decimal("1.5"), "current", "measured", "", "obs-1"),
        ):
            with self.subTest(args=args), self.assertRaises(ValidationError):
                ResourceReading(*args)


class ResourceWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = {}
        User = get_user_model()
        for code in ("ai-operations", "finance", "engineering", "customer-support", "executive"):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW10 {code}", code=f"iw10-{code}", department=department)
            user = User.objects.create_user(email=f"iw10-{code}@example.invalid", password="test-password",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            EmployeeProfile.objects.create(user=user, department=department, role=role,
                employee_id=f"IW10-{code}", status=EmployeeProfile.Status.ACTIVE)
            cls.users[code] = user

    def test_cost_capability_and_sidebar(self):
        url = reverse("internal_ops:infrastructure_economics")
        for code, user in self.users.items():
            self.client.force_login(user)
            allowed = code in ("finance", "executive")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200 if allowed else 403)
            if allowed:
                self.assertContains(response, "Unavailable")
                self.assertContains(response, "Expected subscription value is not collected revenue.")
                self.assertContains(self.client.get(url, {"section": "evidence"}), "Resource evidence contracts")
                self.assertEqual(self.client.post(url).status_code, 405)
            else:
                self.assertNotContains(self.client.get(reverse("internal_ops:dashboard")), url)
                with self.assertRaises(PermissionDenied):
                    contract_rows(user, "cost")

    @patch("apps.internal_ops.resource_views._photographer_rows")
    def test_evidence_sections_do_not_load_workspace_rows(self, rows):
        self.client.force_login(self.users["ai-operations"])
        for name in ("ai_operations", "storage_operations"):
            url = reverse(f"internal_ops:{name}")
            self.assertContains(self.client.get(url, {"section": "evidence"}), "Technical evidence")
            self.assertEqual(self.client.get(url, {"section": "invalid"}).status_code, 404)
            self.assertEqual(self.client.post(url).status_code, 405)
        rows.assert_not_called()

    def test_focused_sections_and_scope(self):
        self.client.force_login(self.users["ai-operations"])
        ai = reverse("internal_ops:ai_operations")
        storage = reverse("internal_ops:storage_operations")
        for section, expected, omitted in (("jobs", "recent_jobs", "workspace_rows"),
                ("balances", "workspace_rows", "recent_jobs"), ("ledger", "recent_transactions", "workspace_rows")):
            response = self.client.get(ai, {"section": section})
            self.assertEqual(response.status_code, 200)
            self.assertIn(expected, response.context)
            self.assertNotIn(omitted, response.context)
        response = self.client.get(storage, {"section": "galleries"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("largest_galleries", response.context)
        self.assertNotIn("workspace_rows", response.context)
        self.client.force_login(self.users["finance"])
        self.assertEqual(self.client.get(storage, {"section": "evidence"}).status_code, 403)

    def test_revoked_actor_cannot_read_contracts(self):
        user = self.users["finance"]
        self.assertTrue(contract_rows(user, "cost"))
        get_user_model().objects.filter(pk=user.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            contract_rows(user, "cost")

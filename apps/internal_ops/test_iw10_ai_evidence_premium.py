"""AI Data Evidence: card rendering, contract integrity and read-only scope."""
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .resource_contracts import contract_rows


class AIDataEvidencePremiumTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email="ae-premium@example.invalid", password="test")
        self.client.force_login(self.admin)
        self.url = reverse("internal_ops:ai_operations")

    @patch("apps.internal_ops.resource_views._photographer_rows")
    def test_cards_preserve_all_authorized_definitions(self, workspace_rows):
        response = self.client.get(self.url, {"section": "evidence"})
        expected = contract_rows(self.admin, "ai")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["resource_contracts"], expected)
        self.assertContains(response, 'class="ae-card"', count=len(expected))
        self.assertNotContains(response, 'class="ai-evidence-row"')
        self.assertContains(response, "Technical evidence")
        self.assertContains(response, "not a current observation")
        for index, row in enumerate(expected, 1):
            self.assertContains(response, f'id="iw10-evidence-{index}"')
            for key in ("label", "basis", "source", "availability"):
                self.assertContains(response, row[key])
        workspace_rows.assert_not_called()
        self.assertEqual(self.client.post(self.url, {"section": "evidence"}).status_code, 405)

    def test_non_employee_cannot_read_cards(self):
        user = get_user_model().objects.create_user(email="ae-customer@example.invalid", password="test")
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url, {"section": "evidence"}).status_code, 403)

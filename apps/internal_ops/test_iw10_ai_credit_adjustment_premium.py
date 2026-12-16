"""Credit adjustment page presentation and existing filter contract."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import PhotographerProfile


class AICreditAdjustmentPremiumTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="ca-premium@example.invalid", password="test")
        owner = User.objects.create_user(email="ca-owner@example.invalid", password="test",
                                        primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.studio = PhotographerProfile.objects.create(user=owner, slug="ca-premium")
        cls.url = reverse("internal_ops:ai_operations")

    def test_request_form_and_exact_workspace_selection(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url, {"section": "approvals", "q": str(self.studio.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "New credit grant request")
        self.assertContains(response, reverse("internal_ops:request_ai_credit_grant"))
        self.assertContains(response, f'value="{self.studio.pk}" selected')
        self.assertContains(response, 'name="units"')
        self.assertContains(response, 'name="reason"')
        self.assertContains(response, "10,000 units or more")
        self.assertContains(response, "No matching AI-credit requests.")
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_no_matching_workspace_has_no_submit_form(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url, {"section": "approvals", "q": "no-such-workspace"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No matching workspaces")
        self.assertNotContains(response, 'name="units"')
        self.assertContains(response, "Credit adjustment requests")

    def test_unprivileged_user_cannot_access_page(self):
        self.client.force_login(self.studio.user)
        self.assertEqual(self.client.get(self.url, {"section": "approvals"}).status_code, 403)

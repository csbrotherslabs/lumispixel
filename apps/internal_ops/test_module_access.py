"""Department module boundaries, including direct requests and navigation."""
import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()
MODULES = ("customers", "ai_operations", "storage_operations", "billing_operations", "reporting")


class InternalModuleAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("customer-support", "ai-operations", "engineering", "finance",
                     "human-resources", "marketing", "executive"):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW2 {code}", code=f"iw23-{code}", department=department)
            user = User.objects.create_user(email=f"iw23-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            EmployeeProfile.objects.create(user=user, employee_id=f"IW23-{code}", department=department,
                role=role, status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code] = user
        cls.admin = User.objects.create_superuser(email="iw23-admin@example.com", password="test-pass-123")
        cls.customer = User.objects.create_user(email="iw23-customer@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        ClientProfile.objects.create(user=cls.customer, display_name="IW23 Customer")
        cls.photographer_user = User.objects.create_user(email="iw23-studio@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.photographer = PhotographerProfile.objects.create(user=cls.photographer_user,
            display_name="IW23 Studio", business_name="IW23 Studio", slug="iw23-studio")
        cls.approval = ApprovalRequest.objects.create(
            requester_user=cls.staff["ai-operations"], kind=ApprovalRequest.Kind.AI_CREDITS,
            risk_level=ApprovalRequest.Risk.MEDIUM, title="IW23 credit", reason="Test",
            target_type="photographer_profile", target_id=str(cls.photographer.pk),
            proposed_changes={"purchased_units": 100})

    def test_department_matrix_and_navigation(self):
        grants = {
            "customer-support": {"customers", "reporting"},
            "ai-operations": {"ai_operations", "storage_operations", "reporting"},
            "engineering": {"storage_operations", "reporting"},
            "finance": {"ai_operations", "billing_operations", "reporting"},
            "human-resources": set(), "marketing": set(),
            "executive": set(MODULES),
        }
        for code, allowed in grants.items():
            self.client.force_login(self.staff[code])
            dashboard = self.client.get(reverse("internal_ops:dashboard"))
            self.assertEqual(dashboard.status_code, 200)
            for name in MODULES:
                with self.subTest(department=code, module=name):
                    url = reverse(f"internal_ops:{name}")
                    navigation_url = reverse("internal_ops:customer_command") if name == "customers" else url
                    if name in allowed:
                        self.assertContains(dashboard, navigation_url)
                        self.assertEqual(self.client.get(url).status_code, 200)
                    else:
                        self.assertNotContains(dashboard, url)
                        self.assertNotContains(dashboard, navigation_url)
                        self.assertEqual(self.client.get(url).status_code, 403)
                    if name == "reporting":
                        check = self.assertContains if name in allowed else self.assertNotContains
                        check(dashboard, f'href="{url}" title="Reporting Center" aria-label="Reporting Center"')
                        check(dashboard, f'href="{url}" aria-label="Open Reporting Center"')

    def test_unrelated_staff_cannot_lookup_customer_details_or_create_view_audit(self):
        self.client.force_login(self.staff["marketing"])
        url = reverse("internal_ops:customer_detail", args=[self.customer.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertFalse(InternalAuditEvent.objects.filter(action="internal.customer.view",
            target_id=str(self.customer.pk)).exists())

    @patch("apps.internal_ops.resource_views.create_approval")
    def test_direct_resource_request_posts_denied_before_service(self, create):
        self.client.force_login(self.staff["marketing"])
        for name in ("request_ai_credit_grant", "request_plan_override"):
            response = self.client.post(reverse(f"internal_ops:{name}"), {
                "photographer": self.photographer.pk, "units": 100, "plan": "pro", "reason": "Denied"})
            self.assertEqual(response.status_code, 403)
        create.assert_not_called()

    @patch("apps.internal_ops.resource_views.read_ai_balance")
    @patch("apps.internal_ops.resource_views.execute_ai_credit_grant")
    def test_unrelated_staff_cannot_open_or_execute_resource_control(self, execute, ensure):
        self.client.force_login(self.staff["marketing"])
        url = reverse("internal_ops:approved_operation", args=[self.approval.reference])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"note": "Denied"}).status_code, 404)
        ensure.assert_not_called()
        execute.assert_not_called()

    def test_superuser_preserves_all_module_access(self):
        self.client.force_login(self.admin)
        for name in MODULES:
            self.assertEqual(self.client.get(reverse(f"internal_ops:{name}")).status_code, 200)

    def test_iw16_navigation_surfaces_share_exact_order_and_scope(self):
        for actor in (*self.staff.values(), self.admin):
            with self.subTest(actor=actor.email):
                self.client.force_login(actor)
                response = self.client.get(reverse("internal_ops:dashboard"))
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                sidebar = html.split('data-sidebar-nav>', 1)[1].split("</nav>", 1)[0]
                shortcuts = html.split('aria-label="Internal workspaces"', 1)[1].split("</section>", 1)[0]
                nav_urls = re.findall(r'<a\b[^>]*href="([^"]+)"', sidebar)
                quick_urls = re.findall(r'<a\b[^>]*href="([^"]+)"', shortcuts)
                self.assertTrue(nav_urls, "No sidebar navigation links found")
                self.assertTrue(quick_urls, "No Command Center shortcuts found")
                self.assertEqual(nav_urls[0], reverse("internal_ops:dashboard"))
                self.assertEqual(nav_urls[1:], quick_urls)
                self.assertEqual(len(nav_urls), len(set(nav_urls)))
                self.assertEqual(sidebar.count('aria-current="location"'), 1)
        self.client.force_login(self.staff["finance"])
        self.assertContains(self.client.get(reverse("internal_ops:dashboard")),
                            'aria-label="Open Infrastructure Economics"')
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("internal_ops:dashboard")),
                            'aria-label="Open Trust &amp; Safety"')

    def test_iw16_subscription_customer_handoff_preserves_destination_scope(self):
        from apps.billing.models import Subscription
        subscription = Subscription.objects.get(photographer=self.photographer)
        url = reverse("internal_ops:subscription_detail", args=[subscription.pk])
        destination = reverse("internal_ops:photographer_detail", args=[self.photographer.pk])
        self.client.force_login(self.staff["finance"])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Open customer workspace")
        self.assertEqual(self.client.get(destination).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertContains(response, f'href="{destination}">Open customer workspace</a>')
        self.assertEqual(self.client.get(destination).status_code, 200)
        self.assertContains(response, 'aria-current="location" href="' +
                            reverse("internal_ops:billing_operations") + '"')

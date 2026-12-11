from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


User = get_user_model()


class InternalSidebarShellTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            email="sidebar-admin@lumispixel.test",
            password="Pass1234!",
        )
        self.client.force_login(self.user)

    def test_internal_shell_includes_responsive_sidebar_controls(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="internalSidebar"')
        self.assertContains(response, "data-sidebar-toggle", count=2)
        self.assertContains(response, "data-sidebar-close", count=2)
        self.assertContains(response, "internal_sidebar.css")
        self.assertContains(response, "internal_sidebar.js")

    def test_sidebar_brand_uses_colored_lumis_mark(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, "lumis_favicon_v2.png")
        self.assertContains(response, 'class="li-brand__word">LUMIS</span>')
        self.assertContains(response, 'class="li-brand__pill">Internal</span>')

    def test_employee_navigation_remains_available_in_sidebar(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, reverse("internal_ops:employees"))
        self.assertContains(response, "Employees")


    def test_shared_shell_accessibility_contract(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, "workspace_design_system.css")
        self.assertContains(response, 'href="#internalMainContent"')
        self.assertContains(response, 'id="internalMainContent" tabindex="-1"')
        self.assertContains(response, 'aria-controls="internalSidebar"', count=2)
        self.assertContains(response, 'aria-current="location"', count=1)
        self.assertContains(response, 'class="li-nav__placeholder" aria-disabled="true"')
        self.assertNotContains(response, 'href="#" title="Reports"')
        response = self.client.get(reverse("internal_ops:employees"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-current="location"', count=1)


    def test_iw4_main_routes_have_shared_header_and_navigation(self):
        for route in ("dashboard", "customers", "employees", "tickets", "ai_operations",
                      "storage_operations", "billing_operations", "automation_center",
                      "email_exceptions", "email_operations", "approvals", "audit", "system"):
            with self.subTest(route=route):
                response = self.client.get(reverse("internal_ops:" + route))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "internal_workspace_components.css")
                self.assertContains(response, "lp-internal-header--hero")
                self.assertContains(response, 'aria-current="location"', count=1)

    def test_iw4_customer_table_and_metrics_have_shared_contract(self):
        response = self.client.get(reverse("internal_ops:customers"), {"q": "unmatched-record"})
        self.assertContains(response, "lp-internal-metrics")
        self.assertContains(response, "lp-kpi-card")
        self.assertContains(response, 'aria-label="Customer accounts table scroll area" tabindex="0"')
        self.assertContains(response, 'scope="col"')
        self.assertContains(response, 'name="q" value="unmatched-record"')
        self.assertContains(response, "No customer accounts match these filters.")

    def test_iw4_keyset_navigation_preserves_signed_links(self):
        from django.template.loader import render_to_string
        html = render_to_string("internal_ops/components/keyset_navigation.html", {
            "navigation": {"first_url": "?q=studio", "next_url": "?q=studio&cursor=signed-token"},
            "page_label": "Workspace pages",
        })
        self.assertIn('aria-label="Workspace pages"', html)
        self.assertIn('href="?q=studio&amp;cursor=signed-token"', html)
        self.assertIn("First page", html)
        self.assertIn("Next page", html)
        self.assertEqual(render_to_string("internal_ops/components/keyset_navigation.html", {
            "navigation": {}, "page_label": "Workspace pages",
        }).strip(), "")

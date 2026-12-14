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

    def test_sidebar_brand_uses_canonical_lumis_wordmark_and_collapsed_mark(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, "lumis_favicon_v2.png")
        self.assertContains(response, 'class="li-brand__logo"')
        self.assertContains(response, 'lumis_logo_v1.png')
        self.assertNotContains(response, 'class="li-brand__word"')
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
        self.assertContains(response, "No matching current customers")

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


    def test_iw4_forms_keep_native_submission_and_required_controls(self):
        for route in ("employee_create", "approval_create", "ai_operations", "billing_operations", "audit", "system"):
            with self.subTest(route=route):
                response = self.client.get(reverse("internal_ops:" + route))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "lp-internal-form")
                self.assertContains(response, "lp-internal-control")
                self.assertContains(response, 'name="csrfmiddlewaretoken"')
                self.assertContains(response, 'method="post"')
        approval = self.client.get(reverse("internal_ops:approval_create"))
        self.assertContains(approval, 'name="reason" rows="5" required')
        self.assertContains(approval, 'name="title" maxlength="180" required')
        audit = self.client.get(reverse("internal_ops:audit"))
        self.assertContains(audit, reverse("internal_ops:audit_export"))
        self.assertContains(audit, 'name="reason" maxlength="500" required')

    def test_iw4_readonly_customer_actions_and_empty_states(self):
        from django.test import override_settings
        from apps.accounts.models import ClientProfile
        customer = User.objects.create_user(
            email="iw4-readonly@example.com", password="Test-password-123",
            first_name="IW4", account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        ClientProfile.objects.create(user=customer, display_name="IW4 customer")
        url = reverse("internal_ops:customer_detail", args=[customer.pk])
        action = reverse("internal_ops:customer_lifecycle_request", args=[customer.pk])
        with override_settings(IW610_LIFECYCLE_ENABLED=False):
            detail = self.client.get(url)
            self.assertEqual(detail.status_code, 200)
            self.assertContains(detail, "Lifecycle controls are disabled pending deployment acceptance.")
            self.assertNotContains(detail, action)
        with override_settings(IW610_LIFECYCLE_ENABLED=True):
            enabled = self.client.get(url)
            self.assertContains(enabled, action)
            self.assertContains(enabled, "Submit for approval")
        self.assertContains(detail, "lp-internal-panel")
        response = self.client.get(reverse("internal_ops:customers"), {"q": "not-found-iw4"})
        self.assertContains(response, "lp-internal-empty")
        self.assertContains(response, "No matching current customers")

    def test_iw4_ticket_composers_keep_visibility_and_submission_contract(self):
        from apps.internal_ops.models import SupportTicket
        customer = User.objects.create_user(
            email="iw4-ticket@example.com", password="Test-password-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        ticket = SupportTicket.objects.create(
            requester=customer, requester_type="client", category=SupportTicket.Category.ACCOUNT,
            subject="IW4 ticket", description="Synthetic issue",
        )
        response = self.client.get(reverse("internal_ops:ticket_detail", args=[ticket.reference]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-describedby="staff-reply-visibility"')
        self.assertContains(response, 'aria-describedby="staff-note-visibility"')
        self.assertContains(response, 'name="action" value="reply"')
        self.assertContains(response, 'name="action" value="note"')
        self.assertContains(response, 'enctype="multipart/form-data"', count=2)
        self.assertContains(response, 'name="reply_token"', count=2)

    def test_internal_account_uses_shared_premium_panel(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertTemplateUsed(response, "partials/account_navigation/premium_panel.html")
        self.assertContains(response, 'id="internal-account-panel"')
        self.assertContains(response, "lp-account-panel--premium")
        self.assertContains(response, reverse("accounts:account-settings"))
        self.assertContains(response, reverse("core:help_center"))
        self.assertContains(response, reverse("accounts:logout"))


    def test_internal_workspace_switcher_has_fallback_and_dark_assets(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, "workspace_switcher.css")
        self.assertContains(response, "workspace_switcher.js")
        self.assertContains(response, 'aria-description="Current workspace: LumisPixel Internal"')
        self.assertContains(response, "data-workspace-fallback")
        self.assertContains(response, 'data-workspace-kind="internal" aria-current="page"')


    def test_compact_internal_navigation_preserves_landmarks_and_mobile_controls(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, 'aria-expanded="false" aria-label="Open navigation"')
        self.assertContains(response, 'aria-label="LumisPixel Internal navigation"')
        self.assertContains(response, 'aria-label="Close navigation"')
        self.assertContains(response, '<small>Administrator</small>')
        self.assertContains(response, reverse("internal_ops:system"))
        self.assertContains(response, 'id="internal-account-panel"')

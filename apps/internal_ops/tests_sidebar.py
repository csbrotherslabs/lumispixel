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



    def test_leadership_navigation_precedes_operations(self):
        import re
        from html import unescape

        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertEqual(response.status_code, 200)
        nav = response.content.decode().split('data-sidebar-nav>', 1)[1].split("</nav>", 1)[0]
        entries = re.findall(
            r'<a\b[^>]*title="([^"]+)"|<span class="li-nav__placeholder"[^>]*title="([^"]+)"'
            r'|<span class="li-nav__section">([^<]+)</span>', nav,
        )
        self.assertEqual([unescape(next(label for label in entry if label)) for entry in entries], [
            "Command Center", "Growth Intelligence", "Reporting Center",
            "Operations", "Customers", "Tickets", "Employees", "Intelligence",
            "AI Operations", "Storage", "Infrastructure Economics", "Billing & Usage",
            "Automation Center", "Governance", "Trust & Safety", "Approvals", "Audit", "System",
        ])
        self.assertIn(
            f'href="{reverse("internal_ops:reporting")}" title="Reporting Center" aria-label="Reporting Center">'
            '<i class="bi bi-file-earmark-bar-graph" aria-hidden="true"></i><span>Reporting Center</span></a>',
            nav,
        )
        self.assertIn(
            f'href="{reverse("internal_ops:growth")}" title="Growth Intelligence"', nav,
        )

    def test_shared_shell_accessibility_contract(self):
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, "workspace_design_system.css")
        self.assertContains(response, 'href="#internalMainContent"')
        self.assertContains(response, 'id="internalMainContent" tabindex="-1"')
        self.assertContains(response, 'aria-controls="internalSidebar"', count=2)
        self.assertContains(response, 'aria-current="location"', count=1)
        reporting_url = reverse("internal_ops:reporting")
        self.assertContains(response, f'href="{reporting_url}" title="Reporting Center" aria-label="Reporting Center"')
        self.assertNotContains(response, 'title="Reporting Center — coming soon"')
        self.assertNotContains(response, 'href="#" title="Reporting Center"')
        response = self.client.get(reporting_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-current="location"', count=1)
        self.assertContains(response, f'aria-current="location" href="{reporting_url}" title="Reporting Center"')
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
        for route in ("employee_create", "approval_create", "audit", "system"):
            with self.subTest(route=route):
                response = self.client.get(reverse("internal_ops:" + route))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "lp-internal-form")
                self.assertContains(response, "lp-internal-control")
                self.assertContains(response, 'name="csrfmiddlewaretoken"')
                self.assertContains(response, 'method="post"')
        # Assert the actual approval form contract, not textarea presentation
        # (rows, attribute order, or whitespace).
        import re
        from html.parser import HTMLParser

        class FormTags(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tags = []

            def handle_starttag(self, tag, attrs):
                self.tags.append((tag, dict(attrs)))

        approval = self.client.get(reverse("internal_ops:approval_create"))
        self.assertEqual(approval.status_code, 200)
        forms = re.findall(r"<form\b[^>]*>.*?</form>", approval.content.decode(),
                           flags=re.DOTALL | re.IGNORECASE)
        approval_forms = []
        for form in forms:
            parser = FormTags()
            parser.feed(form)
            parser.close()
            if any(attrs.get("name") == "reason" for _, attrs in parser.tags):
                approval_forms.append(parser.tags)
        self.assertEqual(len(approval_forms), 1)
        tags = approval_forms[0]
        form_attrs = tags[0][1]
        self.assertEqual(form_attrs.get("method", "").lower(), "post")
        self.assertNotIn("novalidate", form_attrs)
        csrf = [attrs for tag, attrs in tags
                if tag == "input" and attrs.get("name") == "csrfmiddlewaretoken"]
        self.assertEqual(len(csrf), 1)
        self.assertEqual(csrf[0].get("type"), "hidden")
        self.assertTrue(csrf[0].get("value"))
        self.assertNotIn("disabled", csrf[0])

        for name, element, limit in (("reason", "textarea", "4000"),
                                     ("title", "input", "180")):
            with self.subTest(control=name):
                controls = [(tag, attrs) for tag, attrs in tags
                            if attrs.get("name") == name]
                self.assertEqual(len(controls), 1)
                tag, attrs = controls[0]
                self.assertEqual(tag, element)
                self.assertIn("required", attrs)
                self.assertEqual(attrs.get("maxlength"), limit)
                for attribute in ("disabled", "readonly", "form"):
                    self.assertNotIn(attribute, attrs)
                self.assertTrue(attrs.get("id"))
                self.assertTrue(any(tag == "label" and label.get("for") == attrs["id"]
                                    for tag, label in tags))
        self.assertTrue(any(tag == "button" and attrs.get("type") == "submit"
                            and not {"disabled", "formnovalidate", "formaction",
                                     "formmethod", "form"}.intersection(attrs)
                            for tag, attrs in tags))
        audit = self.client.get(reverse("internal_ops:audit"))
        self.assertContains(audit, reverse("internal_ops:audit_export"))
        self.assertContains(audit, 'name="reason" maxlength="500" required')

    def test_iw4_ai_forms_keep_native_submission_in_iw10_sections(self):
        import re
        from apps.accounts.models import PhotographerProfile
        from apps.billing.models import Plan

        Plan.objects.get_or_create(code="free", defaults={
            "name": "Free", "is_active": True, "customer_selectable": True,
        })
        owner = User.objects.create_user(
            email="iw10-sidebar-ai@example.invalid", password="Test-password-123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        workspace = PhotographerProfile.objects.create(user=owner, slug="iw10-sidebar-ai")
        url = reverse("internal_ops:ai_operations")
        action = reverse("internal_ops:request_ai_credit_grant")
        overview = self.client.get(url)
        self.assertEqual(overview.status_code, 200)
        self.assertNotContains(overview, action)
        self.assertContains(overview, "Processing pipelines")

        response = self.client.get(url, {"section": "approvals", "q": str(workspace.pk)})
        self.assertEqual(response.status_code, 200)
        forms = re.findall(r"<form\b[^>]*>.*?</form>", response.content.decode(),
                           flags=re.DOTALL | re.IGNORECASE)
        matches = [form for form in forms if f'action="{action}"' in form.split(">", 1)[0]]
        self.assertEqual(len(matches), 1)
        form = matches[0]
        self.assertIn('class="ca-grant-form"', form)
        self.assertIn('method="post"', form)
        self.assertIn('name="csrfmiddlewaretoken"', form)
        self.assertIn('type="submit"', form)
        for tag, name in (("select", "photographer"), ("input", "units"), ("textarea", "reason")):
            self.assertRegex(form, rf'<{tag}\b(?=[^>]*\bname="{name}")(?=[^>]*\brequired\b)[^>]*>')
        self.assertIn(f'value="{workspace.pk}" selected', form)

    def test_iw4_billing_forms_keep_native_submission_in_iw9_sections(self):
        import re

        from apps.accounts.models import PhotographerProfile
        from apps.billing.models import Plan, Subscription

        Plan.objects.get_or_create(code="free", defaults={
            "name": "Free", "is_active": True, "customer_selectable": True,
        })
        owner = User.objects.create_user(
            email="iw9-sidebar-billing@example.com", password="Test-password-123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        profile = PhotographerProfile.objects.create(
            user=owner, display_name="IW9 Sidebar Billing", slug="iw9-sidebar-billing",
        )
        subscription = Subscription.objects.get(photographer=profile)
        billing = reverse("internal_ops:billing_operations")
        action = reverse("internal_ops:request_plan_override")

        def find_form(response, attribute):
            self.assertEqual(response.status_code, 200)
            # Scope assertions to the actual form, not the shared logout
            # form, unrelated buttons, or arbitrary page text.
            forms = re.findall(r"<form\b[^>]*>.*?</form>", response.content.decode(),
                               flags=re.DOTALL | re.IGNORECASE)
            matches = [form for form in forms if attribute in form.split(">", 1)[0]]
            self.assertEqual(len(matches), 1, attribute)
            form = matches[0]
            self.assertIn("lp-internal-form", form)
            self.assertIn("lp-internal-control", form)
            self.assertIn('type="submit"', form)
            return form

        overview = self.client.get(billing)
        self.assertContains(overview, "Recent workspace subscriptions")
        self.assertNotContains(overview, "Subscription filters")
        self.assertNotContains(overview, "Approval filters")
        self.assertNotContains(overview, action)

        directory = self.client.get(billing, {"section": "subscriptions", "q": "IW9"})
        form = find_form(directory, 'aria-label="Subscription filters"')
        self.assertIn('method="get"', form)
        self.assertIn('name="section" value="subscriptions"', form)
        self.assertIn('name="q" value="IW9"', form)
        for name in ("plan", "status", "provider", "interval"):
            self.assertIn(f'name="{name}"', form)

        approvals = self.client.get(billing, {"section": "approvals"})
        form = find_form(approvals, 'aria-label="Approval filters"')
        self.assertIn('method="get"', form)
        self.assertIn('name="section" value="approvals"', form)
        self.assertIn('name="approval_status"', form)

        detail = self.client.get(reverse("internal_ops:subscription_detail", args=[subscription.pk]))
        self.assertContains(detail, 'id="iw9-override-drawer"')
        form = find_form(detail, f'action="{action}"')
        self.assertIn('method="post"', form)
        self.assertIn('name="csrfmiddlewaretoken"', form)
        self.assertIn(f'name="photographer" value="{profile.pk}"', form)
        for name in ("plan", "billing_interval", "currency", "pricing_mode", "reason"):
            with self.subTest(control=name):
                self.assertRegex(form, rf'<(?:select|textarea)\b(?=[^>]*\bname="{name}")(?=[^>]*\brequired\b)[^>]*>')
        self.assertIn('name="duration_months"', form)
        self.assertIn('name="effective_on"', form)
        self.assertIn("Create approval request", form)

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

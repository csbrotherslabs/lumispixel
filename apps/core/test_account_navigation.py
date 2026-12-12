"""Behavioral contracts for the shared account presentation."""
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from apps.dashboard.test_dashboard import make_user
from apps.internal_ops.decorators import internal_employee_required
from apps.internal_ops.models import Department, EmployeeProfile, InternalRole
from apps.notifications.models import Notification
from apps.notifications.templatetags.notification_tags import unread_notifications


class AccountNavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = make_user("nav-client@example.com", User.PrimaryRole.CLIENT)
        ClientProfile.objects.update_or_create(user=cls.customer, defaults={"onboarding_completed": True})
        cls.owner = make_user("nav-owner@example.com")
        cls.studio = PhotographerProfile.objects.create(
            user=cls.owner, slug="nav-owner", onboarding_completed=True,
        )
        cls.employee_user = make_user("nav-employee@example.com", User.PrimaryRole.CLIENT)
        department = Department.objects.get(code="customer-support")
        role = InternalRole.objects.create(name="Navigation support specialist",
            code="nav-support-specialist", department=department)
        cls.employee = EmployeeProfile.objects.create(
            user=cls.employee_user, employee_id="NAV-01", title="Support Specialist",
            department=department, role=role, status=EmployeeProfile.Status.ACTIVE,
        )
        Notification.objects.bulk_create([
            Notification(recipient=cls.customer, title="Synthetic", message="Test") for _ in range(12)
        ] + [
            Notification(recipient=cls.owner, title="Owner update", message="Test"),
            Notification(recipient=cls.employee_user, title="Employee update", message="Test"),
            Notification(recipient=cls.employee_user, title="Read update", message="Test", is_read=True),
        ])

    def test_public_account_is_authenticated_only_and_preserves_controls(self):
        public = self.client.get(reverse("core:index"))
        self.assertNotContains(public, 'class="lp-account-cluster')
        self.assertNotContains(public, "account_navigation.css")
        self.client.force_login(self.customer)
        response = self.client.get(reverse("core:index"))
        self.assertContains(response, "lp-account-cluster--public")
        self.assertContains(response, 'data-notification-open')
        self.assertContains(response, 'aria-label="Notifications, 12 unread"')
        self.assertContains(response, "10+")
        self.assertContains(response, 'data-lpp-disclosure')
        self.assertContains(response, reverse("accounts:account-settings"))
        self.assertContains(response, reverse("accounts:logout"))

    def test_client_dashboard_uses_light_cluster_and_client_label(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("clients:dashboard"))
        self.assertContains(response, "lp-account-cluster--client")
        self.assertContains(response, "lp-account-panel--premium")
        self.assertContains(response, 'class="lp-account-role">Client</small>')
        self.assertContains(response, 'aria-label="Notifications, 12 unread"')
        self.assertContains(response, "data-workspace-switcher")
        self.assertNotContains(response, "homepage_pricing.js")

    def test_photographer_workspace_keeps_notification_and_profile_hooks(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("photographer_workspace:dashboard"))
        self.assertContains(response, "lp-account-cluster--workspace")
        self.assertContains(response, "lpw-profile-dropdown lp-account-panel--premium")
        self.assertContains(response, 'aria-label="Notifications, 1 unread"')
        self.assertContains(response, "data-profile-toggle")
        self.assertContains(response, "data-profile-dropdown")
        self.assertContains(response, "data-workspace-switcher")

    def test_internal_employee_and_superuser_have_real_role_and_private_count(self):
        self.client.force_login(self.employee_user)
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, "lp-account-cluster--internal")
        self.assertContains(response, 'class="lp-account-role">Support Specialist</small>')
        self.assertContains(response, 'aria-label="Notifications, 1 unread"')
        self.assertContains(response, "data-internal-account")
        admin = User.objects.create_superuser(email="nav-admin@example.com", password="test-pass-123")
        self.client.force_login(admin)
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertContains(response, 'class="lp-account-role">Administrator</small>')
        self.assertNotContains(response, 'aria-label="Notifications, 1 unread"')

    def test_internal_count_uses_scoped_query_and_request_local_cache(self):
        request = RequestFactory().get("/internal/")
        request.user = User.objects.get(pk=self.employee_user.pk)

        @internal_employee_required
        def endpoint(req):
            self.assertEqual(req.employee_profile.pk, self.employee.pk)
            self.assertEqual(unread_notifications({"request": req}), 1)
            return HttpResponse("ok")

        # One joined identity read plus one authorization-scoped unread count.
        with self.assertNumQueries(2):
            self.assertEqual(endpoint(request).status_code, 200)
        with self.assertNumQueries(0):
            self.assertEqual(unread_notifications({"request": request}), 1)

    def test_bell_markup_has_no_db_work_or_fake_count(self):
        with self.assertNumQueries(0):
            html = render_to_string("partials/account_navigation/notification.html",
                                    {"unread": 0, "drawer": True})
        self.assertIn('aria-label="Notifications"', html)
        self.assertNotIn("lp-notification-count", html)
        self.assertIn("data-notification-open", html)

    def test_roleless_employee_cannot_enter_internal_but_keeps_customer_notifications(self):
        EmployeeProfile.objects.filter(pk=self.employee.pk).update(role=None)
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)
        self.assertContains(self.client.get(reverse("core:index")), 'aria-label="Notifications, 1 unread"')

    def test_authorized_internal_entry_is_in_workspace_options(self):
        for route in ("core:index", "core:pricing", "core:products"):
            self.client.force_login(self.employee_user)
            response = self.client.get(reverse(route))
            self.assertTemplateUsed(response, "partials/account_navigation/premium_panel.html")
            self.assertContains(response, 'data-workspace-kind="internal"', count=1)
            self.assertContains(response, '<strong>LumisPixel Internal</strong>')
        admin = User.objects.create_superuser(email="nav-workspace-admin@example.com", password="test-pass-123")
        self.client.force_login(admin)
        response = self.client.get(reverse("core:index"))
        self.assertContains(response, "data-workspace-switcher")
        self.assertContains(response, 'data-workspace-kind="internal"', count=1)
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 200)

    def test_internal_workspace_option_not_visible_to_unauthorized_users(self):
        self.client.force_login(self.customer)
        self.assertNotContains(self.client.get(reverse("core:index")), 'data-workspace-kind="internal"')
        self.client.force_login(self.employee_user)
        EmployeeProfile.objects.filter(pk=self.employee.pk).update(role=None)
        self.assertNotContains(self.client.get(reverse("core:index")), 'data-workspace-kind="internal"')
        self.assertEqual(self.client.get(reverse("internal_ops:dashboard")).status_code, 403)
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("core:index")), 'data-workspace-kind="internal"')


    def test_internal_options_are_on_demand_and_private(self):
        from unittest.mock import patch
        ClientProfile.objects.update_or_create(
            user=self.employee_user, defaults={"onboarding_completed": True},
        )
        self.client.force_login(self.employee_user)
        url = reverse("internal_ops:workspace_options")
        with patch("apps.dashboard.access.available_studio_accesses") as discover:
            response = self.client.get(reverse("internal_ops:dashboard"))
            discover.assert_not_called()
        self.assertContains(response, 'data-workspace-options-url="' + url + '"')
        self.assertContains(response, "data-workspace-fallback")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-workspace-kind="internal" aria-current="page"')
        self.assertContains(response, 'name="workspace" value="client"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertNotContains(response, f"value=\"studio:{self.studio.pk}\"")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("private", response["Cache-Control"])
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_internal_options_reauthorize_each_request(self):
        url = reverse("internal_ops:workspace_options")
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(url).status_code, 200)
        EmployeeProfile.objects.filter(pk=self.employee.pk).update(role=None)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)


    def test_workspace_choices_open_in_new_tabs_without_changing_post_contract(self):
        from html.parser import HTMLParser

        class OptionsParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.destinations = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "a" and "lp-switcher__option" in attrs.get("class", "").split():
                    self.destinations.append((tag, attrs))
                elif tag == "form":
                    self.destinations.append((tag, attrs))

        html = render_to_string("partials/workspace_switcher_options.html", {
            "professional_url": reverse("accounts:professional-dashboard"),
            "can_access_internal_workspace": True,
            "workspace_current": {"value": "client"},
            "workspace_choices": [
                {"value": "client", "name": "Client Dashboard", "kind": "client"},
                {"value": "studio:123", "name": "Example studio", "kind": "studio"},
            ],
        }, request=RequestFactory().get("/"))
        parser = OptionsParser()
        parser.feed(html)
        self.assertEqual(len(parser.destinations), 4)
        for tag, attrs in parser.destinations:
            self.assertEqual(attrs["target"], "_blank")
            self.assertIn("noopener", attrs["rel"].split())
            if tag == "form":
                self.assertEqual(attrs["method"], "post")
                self.assertEqual(attrs["action"], reverse("accounts:workspace-select"))
        self.assertIn('name="csrfmiddlewaretoken"', html)
        self.assertIn('name="workspace" value="client"', html)
        self.assertIn('name="workspace" value="studio:123"', html)


    def test_client_navigation_lists_internal_only_in_workspace_selector(self):
        from html.parser import HTMLParser

        class InternalLinkParser(HTMLParser):
            def __init__(self, destination):
                super().__init__()
                self.destination = destination
                self.links = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "a" and attrs.get("href") == self.destination:
                    self.links.append(attrs)

        ClientProfile.objects.update_or_create(
            user=self.employee_user, defaults={"onboarding_completed": True},
        )
        self.client.force_login(self.employee_user)
        response = self.client.get(reverse("clients:dashboard"))
        self.assertEqual(response.status_code, 200)
        parser = InternalLinkParser(reverse("internal_ops:dashboard"))
        parser.feed(response.content.decode(response.charset))
        self.assertTrue(parser.links)
        for attrs in parser.links:
            self.assertEqual(attrs.get("data-workspace-kind"), "internal")
            self.assertIn("lp-switcher__option", attrs.get("class", "").split())
            self.assertEqual(attrs.get("target"), "_blank")
            self.assertIn("noopener", attrs.get("rel", "").split())

        self.client.force_login(self.customer)
        response = self.client.get(reverse("clients:dashboard"))
        self.assertNotContains(response, 'data-workspace-kind="internal"')
        self.assertNotContains(response, 'href="' + reverse("internal_ops:dashboard") + '"')

"""Mobile account drawer regression tests without workspace or notification queries."""

from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from apps.accounts.models import User


class MobileSidebarTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get("/client/")
        self.request.user = User(
            first_name="Sam", last_name="Example", email="login@example.com",
            primary_role=User.PrimaryRole.CLIENT,
        )
        self.request._notification_unread = (self.request.user.pk, 9)
        self.personal = dict(value="client", kind="client", active=True, name="Client Dashboard")
        self.studio = dict(value="studio:7", kind="studio", active=False, name="Example Studio",
                           role="Lead Photographer", initials="ES")

    def sidebar(self, **kwargs):
        return render_to_string("partials/mobile_responsive.html", {
            "request": self.request, "csrf_token": "test-token",
            "workspace_current": self.personal, "workspace_choices": [self.personal], **kwargs,
        })

    def test_inline_alternatives_preserve_posts_and_one_badge(self):
        html = self.sidebar(workspace_choices=[self.studio, self.personal], professional_url="/pro/")
        self.assertIn("Sam Example", html)
        self.assertNotIn(self.request.user.email, html)
        self.assertEqual(html.count("bi-bell"), 1)
        self.assertEqual(html.count("mobile-account-links__count"), 1)
        self.assertIn("data-workspace-switcher", html)
        self.assertIn("My Professional Space", html)
        self.assertIn("Lead Photographer", html)
        self.assertNotIn('value="client"', html)
        self.assertIn('value="studio:7"', html)
        self.assertNotIn("LumisPixel Internal", html)
        self.assertIn(reverse("accounts:workspace-select"), html)
        self.assertIn(reverse("accounts:logout"), html)
        self.assertEqual(html.count('method="post"'), 2)
        self.assertEqual(html.count('name="csrfmiddlewaretoken"'), 2)
        self.assertEqual(html.count('target="_blank" rel="noopener"'), 2)
        self.assertIn('class="mobile-main-panel"', html)

    def test_name_never_falls_back_to_login_email(self):
        self.request.user.last_name = ""
        self.assertInHTML('<strong class="lp-account-name">Sam</strong>', self.sidebar())
        self.request.user.first_name = ""
        html = self.sidebar()
        self.assertInHTML('<strong class="lp-account-name">My Account</strong>', html)
        self.assertNotIn(self.request.user.email, html)

    def test_single_workspace_has_no_empty_disclosure(self):
        self.request._notification_unread = (self.request.user.pk, 0)
        html = self.sidebar()
        self.assertIn("Client Dashboard", html)
        self.assertNotIn("data-workspace-switcher", html)
        self.assertNotIn("mobile-account-links__count", html)

    def test_internal_choice_and_inactive_destination_remain_available(self):
        html = self.sidebar(can_access_internal_workspace=True)
        self.assertIn("LumisPixel Internal", html)
        self.personal["active"] = False
        self.assertIn('value="client"', self.sidebar())

    def test_standard_switcher_keeps_current_option_and_help(self):
        html = render_to_string("partials/workspace_switcher.html", {
            "workspace_current": self.personal, "workspace_choices": [self.personal],
            "csrf_token": "test-token",
        })
        self.assertIn('value="client"', html)
        self.assertIn('aria-current="true"', html)
        self.assertIn("Workspaces open in a new tab", html)

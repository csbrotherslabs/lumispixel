from django.test import Client as Browser, TestCase
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from apps.dashboard.models import StudioMembership
from apps.dashboard.studio_urls import studio_url


class WorkspaceSelectionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="switcher@example.com", password="TestPass123!",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
            last_active_workspace=User.Workspace.PHOTOGRAPHER)
        self.studio = PhotographerProfile.objects.create(user=self.user, business_name="Own Studio", onboarding_completed=True)
        ClientProfile.objects.create(user=self.user, onboarding_completed=True)
        owner = User.objects.create_user(email="other-switcher@example.com", password="TestPass123!",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.other = PhotographerProfile.objects.create(user=owner, business_name="Second Studio", onboarding_completed=True)
        self.membership = StudioMembership.objects.create(studio=self.other, user=self.user,
            role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)
        unrelated = User.objects.create_user(email="unrelated-switcher@example.com", password="TestPass123!")
        self.foreign = PhotographerProfile.objects.create(user=unrelated, business_name="Hidden Studio", onboarding_completed=True)
        self.select_url = reverse("accounts:workspace-select")
        self.client.force_login(self.user)

    def choose(self, value):
        return self.client.post(self.select_url, {"workspace": value})

    def test_switcher_lists_only_authorized_contexts_and_identifies_active_studio(self):
        response = self.client.get(studio_url(self.other, "photographer_workspace:dashboard"))
        self.assertEqual(response.status_code, 200)
        choices = response.context["workspace_choices"]
        self.assertEqual({choice["value"] for choice in choices}, {"client", f"studio:{self.studio.pk}", f"studio:{self.other.pk}"})
        self.assertEqual(response.context["workspace_current"]["value"], f"studio:{self.other.pk}")
        self.assertEqual(response.context["workspace_current"]["role"], "Photographer")
        self.assertContains(response, 'aria-label="Switch workspace"')
        self.assertNotContains(response, "Hidden Studio")

    def test_switch_persists_preference_and_login_destination(self):
        destination = studio_url(self.other, "photographer_workspace:dashboard")
        self.assertRedirects(self.choose(f"studio:{self.other.pk}"), destination, fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.preferred_studio_id, self.other.pk)
        self.assertEqual(self.user.last_active_workspace, User.Workspace.PHOTOGRAPHER)
        self.client.logout()
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(reverse("accounts:post-login-redirect")), destination, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("photographer_workspace:dashboard")), destination, fetch_redirect_response=False)

    def test_switch_to_client_keeps_studio_memberships_and_preference(self):
        self.choose(f"studio:{self.other.pk}")
        self.assertRedirects(self.choose("client"), reverse("clients:dashboard"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.last_active_workspace, User.Workspace.CLIENT)
        self.assertEqual(self.user.preferred_studio_id, self.other.pk)
        self.assertRedirects(self.client.get(reverse("accounts:post-login-redirect")), reverse("clients:dashboard"), fetch_redirect_response=False)
        response = self.client.get(reverse("clients:dashboard"))
        self.assertEqual(response.context["workspace_current"]["value"], "client")
        self.assertTrue(StudioMembership.objects.filter(pk=self.membership.pk, status=StudioMembership.Status.ACTIVE).exists())

    def test_switch_never_changes_another_tabs_route_or_permissions(self):
        own = studio_url(self.studio, "photographer_workspace:dashboard")
        other = studio_url(self.other, "photographer_workspace:dashboard")
        self.choose(f"studio:{self.other.pk}")
        own_page = self.client.get(own)
        other_page = self.client.get(other)
        self.assertEqual(own_page.context["workspace_current"]["value"], f"studio:{self.studio.pk}")
        self.assertEqual(other_page.context["workspace_current"]["value"], f"studio:{self.other.pk}")
        self.assertContains(own_page, studio_url(self.studio, "photographer_workspace:financial_overview"))
        self.assertNotContains(other_page, studio_url(self.other, "photographer_workspace:financial_overview"))
        self.assertEqual(self.client.get(studio_url(self.other, "photographer_workspace:financial_overview")).status_code, 403)
        self.assertEqual(self.client.post(reverse("photographer_workspace:add_client"), {}).status_code, 409)

    def test_revocation_removes_choice_and_revalidates_saved_preference(self):
        self.choose(f"studio:{self.other.pk}")
        self.membership.status = StudioMembership.Status.SUSPENDED
        self.membership.save(update_fields=["status"])
        response = self.client.get(studio_url(self.other, "photographer_workspace:dashboard"), HTTP_ACCEPT="text/html")
        self.assertContains(response, "Workspace unavailable", status_code=403)
        self.assertNotContains(response, "Second Studio", status_code=403)
        self.assertEqual(self.choose(f"studio:{self.other.pk}").status_code, 403)
        self.assertRedirects(self.client.get(reverse("accounts:post-login-redirect")), studio_url(self.studio, "photographer_workspace:dashboard"), fetch_redirect_response=False)

    def test_switch_is_post_only_csrf_protected_and_has_no_open_redirect(self):
        self.assertEqual(self.client.get(self.select_url).status_code, 405)
        browser = Browser(enforce_csrf_checks=True)
        browser.force_login(self.user)
        self.assertEqual(browser.post(self.select_url, {"workspace": "client"}).status_code, 403)
        self.assertEqual(self.choose(f"studio:{self.foreign.pk}").status_code, 403)
        self.assertEqual(self.choose("https://example.com").status_code, 400)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.preferred_studio_id)

    def test_account_without_client_profile_cannot_select_client(self):
        self.user.client_profile.delete()
        self.assertEqual(self.choose("client").status_code, 403)
        response = self.client.get(studio_url(self.studio, "photographer_workspace:dashboard"))
        self.assertNotIn("client", {choice["value"] for choice in response.context["workspace_choices"]})

    def test_shared_account_switcher_marks_current_preferred_context(self):
        self.choose("client")
        response = self.client.get(reverse("accounts:account-settings"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["workspace_current"]["value"], "client")
        self.assertContains(response, "Current workspace")
        self.assertContains(response, 'value="client" class="lp-switcher__option is-current"')
        self.assertNotContains(response, "Hidden Studio")

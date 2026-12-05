from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse as legacy_reverse

from apps.accounts.models import PhotographerProfile, User
from apps.dashboard.models import StudioMembership
from apps.dashboard.studio_urls import studio_url
from apps.dashboard.workspace_links import (
    redirect, reverse, scope_workspace_url, workspace_link_context,
)


class WorkspaceLinkTests(SimpleTestCase):
    def test_scope_preserves_query_fragment_and_exempt_links(self):
        original = "/photographer/workspace/bookings/?view=list&member=1#schedule"
        with workspace_link_context(12):
            self.assertEqual(scope_workspace_url(original),
                             "/photographer/workspace/studios/12/bookings/?view=list&member=1#schedule")
            for value in (
                "/photographer/workspace/studios/24/bookings/",
                "/photographer/workspace/team/invitations/accept/token/",
                "/api/visual-search/photos/",
                "https://example.com/photographer/workspace/bookings/",
                "//example.com/photographer/workspace/bookings/",
                "#booking", "?view=list",
            ):
                self.assertEqual(scope_workspace_url(value), value)
        self.assertEqual(scope_workspace_url(original), original)

    def test_named_routes_and_redirects_follow_context_without_session(self):
        name = "photographer_workspace:booking_detail"
        original = legacy_reverse(name, args=[5])
        with workspace_link_context(12):
            self.assertEqual(reverse(name, args=[5]),
                             "/photographer/workspace/studios/12/bookings/5/")
            with workspace_link_context(24):
                self.assertEqual(redirect(name, pk=5)["Location"],
                                 "/photographer/workspace/studios/24/bookings/5/")
            self.assertEqual(reverse(name, args=[5]),
                             "/photographer/workspace/studios/12/bookings/5/")
        self.assertEqual(reverse(name, args=[5]), original)

    def test_template_url_and_asvar_are_scoped(self):
        tpl = Template(
            "{% url 'photographer_workspace:bookings' %}|"
            "{% url 'photographer_workspace:booking_detail' 5 as detail %}{{ detail }}"
        )
        with workspace_link_context(12):
            self.assertEqual(
                tpl.render(Context()),
                "/photographer/workspace/studios/12/bookings/|"
                "/photographer/workspace/studios/12/bookings/5/",
            )
        self.assertEqual(tpl.render(Context()),
                         "/photographer/workspace/bookings/|/photographer/workspace/bookings/5/")

    def test_context_resets_after_error(self):
        with self.assertRaises(RuntimeError):
            with workspace_link_context(12):
                raise RuntimeError("view failed")
        self.assertEqual(reverse("photographer_workspace:dashboard"),
                         legacy_reverse("photographer_workspace:dashboard"))

    def test_invitation_acceptance_remains_global(self):
        name = "photographer_workspace:invitation_accept"
        with workspace_link_context(12):
            self.assertEqual(reverse(name, kwargs={"token": "example"}),
                             legacy_reverse(name, kwargs={"token": "example"}))


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ScopedWorkspaceRouteTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="scoped-owner@example.com", password="password123",
            first_name="Studio", last_name="Owner",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, onboarding_completed=True,
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        self.studio = PhotographerProfile.objects.create(
            user=self.owner, display_name="Scoped Studio", onboarding_completed=True,
        )
        self.client.force_login(self.owner)

    def test_dashboard_renders_scoped_navigation_and_legacy_still_works(self):
        scoped = studio_url(self.studio, "photographer_workspace:dashboard")
        response = self.client.get(scoped)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, studio_url(self.studio, "photographer_workspace:bookings"))
        self.assertContains(response, studio_url(self.studio, "photographer_workspace:galleries"))
        self.assertIn("no-store", response["Cache-Control"])
        legacy = legacy_reverse("photographer_workspace:dashboard")
        self.assertEqual(self.client.get(legacy).status_code, 200)
        self.assertEqual(reverse("photographer_workspace:dashboard"), legacy)

    def test_scoped_post_invitation_persists_in_studio_and_redirects_scoped(self):
        url = studio_url(self.studio, "photographer_workspace:invite_member")
        response = self.client.post(url, {
            "first_name": "Avery", "last_name": "Stone",
            "email": "scoped-member@example.com", "role": "photographer",
            "primary_location": "Downtown", "phone": "+1 555 123 4567",
            "specialties": "Portraits", "message": "Welcome aboard",
        })
        self.assertRedirects(response,
                             studio_url(self.studio, "photographer_workspace:team_members"),
                             fetch_redirect_response=False)
        self.assertTrue(StudioMembership.objects.filter(
            studio=self.studio, invitation_email="scoped-member@example.com",
        ).exists())

    def test_unauthorized_studio_is_denied_for_get_and_post(self):
        other = User.objects.create_user(
            email="other-scoped@example.com", password="password123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, onboarding_completed=True,
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        studio = PhotographerProfile.objects.create(
            user=other, display_name="Other Studio", onboarding_completed=True,
        )
        self.assertEqual(self.client.get(studio_url(studio, "photographer_workspace:dashboard")).status_code, 403)
        self.assertEqual(self.client.post(studio_url(studio, "photographer_workspace:invite_member"), {}).status_code, 403)
        self.assertFalse(StudioMembership.objects.filter(studio=studio).exists())

    def test_unknown_and_global_token_routes_are_not_dispatched(self):
        root = studio_url(self.studio, "photographer_workspace:dashboard")
        self.assertEqual(self.client.get(root + "not-a-route/").status_code, 404)
        self.assertEqual(self.client.get(root + "team/invitations/accept/token/").status_code, 404)

    def test_team_form_action_is_scoped_and_csrf_remains_required(self):
        from django.test import Client
        form_url = studio_url(self.studio, "photographer_workspace:invite_member")
        team_url = studio_url(self.studio, "photographer_workspace:team_members")
        response = self.client.get(team_url)
        self.assertContains(response, 'action="' + form_url + '"')
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(form_url, {}).status_code, 403)

    def test_explicit_nondefault_membership_and_revocation(self):
        other = User.objects.create_user(
            email="second-scoped@example.com", password="password123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, onboarding_completed=True,
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        studio = PhotographerProfile.objects.create(
            user=other, display_name="Second Studio", onboarding_completed=True,
        )
        membership = StudioMembership.objects.create(
            studio=studio, user=self.owner, invitation_email=self.owner.email,
            role=StudioMembership.Role.PHOTOGRAPHER,
            status=StudioMembership.Status.ACTIVE,
        )
        other_url = studio_url(studio, "photographer_workspace:dashboard")
        own_url = studio_url(self.studio, "photographer_workspace:dashboard")
        response = self.client.get(other_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, studio_url(studio, "photographer_workspace:bookings"))
        self.assertEqual(self.client.get(own_url).status_code, 200)
        self.assertEqual(self.client.get(other_url).status_code, 200)
        membership.status = StudioMembership.Status.SUSPENDED
        membership.save(update_fields=["status"])
        self.assertEqual(self.client.get(other_url).status_code, 403)
        self.assertEqual(self.client.post(studio_url(studio, "photographer_workspace:add_client"), {}).status_code, 403)
        self.assertEqual(self.client.get(own_url).status_code, 200)
        self.assertEqual(self.client.post(legacy_reverse("photographer_workspace:add_client"), {}).status_code, 409)


    def test_external_owner_api_has_explicit_studio_scope(self):
        from apps.galleries.models import Gallery
        gallery = Gallery.objects.create(photographer=self.studio, name="Owned gallery", slug="owned-gallery")
        url = studio_url(self.studio, "visual_search:ai-discovery-settings", args=[gallery.pk])
        self.assertIn("/external/api/visual-search/", url)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("semantic_enabled", response.json())

    def test_member_cannot_invoke_owner_api_in_another_studio(self):
        from apps.galleries.models import Gallery
        other = User.objects.create_user(email="api-owner@example.com", password="password123", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        studio = PhotographerProfile.objects.create(user=other, onboarding_completed=True)
        member = StudioMembership.objects.create(studio=studio, user=self.owner, role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)
        gallery = Gallery.objects.create(photographer=studio, name="Other gallery", slug="other-gallery")
        gallery.assigned_members.add(member)
        url = studio_url(studio, "visual_search:ai-discovery-settings", args=[gallery.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"semantic_enabled": True}, content_type="application/json").status_code, 403)
        self.assertEqual(self.client.get(studio_url(self.studio, "visual_search:ai-discovery-settings", args=[gallery.pk])).status_code, 404)

    def test_two_studios_keep_records_and_legacy_writes_separate(self):
        from apps.clients.models import Client
        from apps.galleries.models import Gallery
        other = User.objects.create_user(email="record-owner@example.com", password="password123", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        studio = PhotographerProfile.objects.create(user=other, onboarding_completed=True)
        membership = StudioMembership.objects.create(studio=studio, user=self.owner, role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)
        own = Client.objects.create(photographer=self.studio, first_name="Own Client", email="own-record@example.com")
        assigned = Client.objects.create(photographer=studio, first_name="Assigned Client", email="assigned-record@example.com")
        private = Client.objects.create(photographer=studio, first_name="Private Client", email="private-record@example.com")
        assigned.assigned_members.add(membership)
        for selected, allowed, denied in [(self.studio, own, assigned), (studio, assigned, own), (studio, assigned, private)]:
            response = self.client.get(studio_url(selected, "photographer_workspace:client_detail", args=[allowed.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.client.get(studio_url(selected, "photographer_workspace:client_detail", args=[denied.pk])).status_code, 404)
        first = Gallery.objects.create(photographer=self.studio, name="Own", slug="own-gallery")
        second = Gallery.objects.create(photographer=studio, name="Assigned", slug="assigned-gallery")
        second.assigned_members.add(membership)
        url = studio_url(studio, "photographer_workspace:gallery_actions")
        self.assertEqual(self.client.post(url, {"gallery_ids": [first.pk, second.pk], "action": "delete"}).status_code, 403)
        self.assertTrue(Gallery.objects.filter(pk=first.pk).exists())
        self.assertTrue(Gallery.objects.filter(pk=second.pk).exists())
        legacy = legacy_reverse("photographer_workspace:gallery_actions")
        self.assertEqual(self.client.post(legacy, {"gallery_ids": [first.pk], "action": "delete"}).status_code, 409)
        self.assertTrue(Gallery.objects.filter(pk=first.pk).exists())
        self.assertRedirects(self.client.get(legacy_reverse("photographer_workspace:dashboard")),
                             studio_url(self.studio, "photographer_workspace:dashboard"), fetch_redirect_response=False)

    def test_external_dispatch_never_reaches_public_or_client_routes(self):
        root = studio_url(self.studio, "photographer_workspace:dashboard")
        self.assertEqual(self.client.get(root + "external/api/locations/regions/").status_code, 404)
        self.assertEqual(self.client.get(root + "external/api/visual-search/selfie/privacy/").status_code, 404)

    def test_ambiguous_legacy_resource_read_does_not_choose_a_studio(self):
        other = User.objects.create_user(email="ambiguous-read@example.com", password="password123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        studio = PhotographerProfile.objects.create(user=other, onboarding_completed=True)
        StudioMembership.objects.create(studio=studio, user=self.owner, role=StudioMembership.Role.PHOTOGRAPHER,
            status=StudioMembership.Status.ACTIVE)
        response = self.client.get(legacy_reverse("photographer_workspace:booking_detail", args=[1]))
        self.assertEqual(response.status_code, 403)
        self.assertIn("no-store", response["Cache-Control"])

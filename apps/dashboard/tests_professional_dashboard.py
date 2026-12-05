from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.clients.models import Client, ClientSession
from apps.notifications.models import Notification
from .models import ScheduleConstraint, StudioMembership, StudioRole
from .studio_urls import studio_url


class ProfessionalDashboardTests(TestCase):
    def setUp(self):
        self.user = self.account("professional@example.com")
        self.own = self.studio(self.user, "Own studio")
        self.other = self.studio(self.account("other-pro@example.com"), "Other studio")
        self.foreign = self.studio(self.account("foreign-pro@example.com"), "Foreign secret")
        self.member = StudioMembership.objects.create(studio=self.other, user=self.user,
            role=StudioMembership.Role.MANAGER, status=StudioMembership.Status.ACTIVE)
        self.now = timezone.now()
        self.url = reverse("accounts:professional-dashboard")
        self.client.force_login(self.user)

    def account(self, email):
        return User.objects.create_user(email=email, account_status=User.AccountStatus.ACTIVE,
                                        email_verified=True)

    def studio(self, user, name):
        return PhotographerProfile.objects.create(user=user, business_name=name, onboarding_completed=True)

    def shoot(self, studio, title, *, member=None, status=ClientSession.Status.CONFIRMED):
        client = Client.objects.create(photographer=studio, first_name="Private client")
        booking = ClientSession.objects.create(photographer=studio, client=client, event_title=title,
            session_type="Portrait", starts_at=self.now + timedelta(days=2), status=status,
            notes="Private business notes", booking_value=99999)
        if member:
            booking.assigned_members.add(member)
        return booking

    def invite(self, studio, email, *, expires=None, user=None):
        return StudioMembership.objects.create(studio=studio, user=user, invitation_email=email,
            status=StudioMembership.Status.INVITED, invitation_token_digest="a" * 64,
            invitation_expires_at=expires or self.now + timedelta(days=2))

    def test_personal_shoots_not_manager_business_records(self):
        own = self.shoot(self.own, "Owner shoot")
        assigned = self.shoot(self.other, "My assigned shoot", member=self.member)
        self.shoot(self.other, "Unassigned manager shoot")
        foreign = self.shoot(self.foreign, "Foreign booking")
        # The ordinary relationship writer must reject cross-studio assignments.
        with self.assertRaises(ValidationError), transaction.atomic():
            foreign.assigned_members.add(self.member)
        self.assertFalse(foreign.assigned_members.exists())
        # Simulate pre-existing corruption below the related-manager guard.
        # The read path must still exclude the foreign booking.
        field = ClientSession._meta.get_field("assigned_members")
        link = field.remote_field.through.objects.create(**{
            field.m2m_field_name() + "_id": foreign.pk,
            field.m2m_reverse_field_name() + "_id": self.member.pk,
        })
        self.assertIsNotNone(link.pk)
        self.assertTrue(foreign.assigned_members.filter(pk=self.member.pk).exists())
        self.shoot(self.other, "Cancelled shoot", member=self.member, status=ClientSession.Status.CANCELLED)
        staff = StudioMembership.objects.create(studio=self.own, user=self.account("staff-pro@example.com"),
            role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)
        self.shoot(self.own, "Staff only shoot", member=staff)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["shoot_count"], 2)
        for studio, booking in [(self.own, own), (self.other, assigned)]:
            self.assertContains(response, booking.event_title)
            self.assertContains(response, studio_url(studio, "photographer_workspace:booking_detail", kwargs={"pk": booking.pk}))
        for secret in ["Foreign secret", "Foreign booking", "Unassigned manager shoot", "Staff only shoot",
                       "Cancelled shoot", "Private business notes", "99999", "Private client"]:
            self.assertNotContains(response, secret)
        self.assertIn("no-store", response["Cache-Control"])

    def test_revocation_removes_studio_and_assignments(self):
        self.shoot(self.other, "Revoked shoot", member=self.member)
        self.member.status = StudioMembership.Status.SUSPENDED
        self.member.save(update_fields=["status"])
        response = self.client.get(self.url)
        self.assertNotContains(response, "Other studio")
        self.assertNotContains(response, "Revoked shoot")

    def test_role_view_restriction_hides_assignments(self):
        role = StudioRole.objects.create(studio=self.other, name="No access", code="no-access")
        self.member.access_role = role
        self.member.save(update_fields=["access_role"])
        self.shoot(self.other, "Restricted shoot", member=self.member)
        response = self.client.get(self.url)
        self.assertNotContains(response, "Restricted shoot")

    def test_invitation_requires_verified_matching_recipient_and_validity(self):
        pending = self.studio(self.account("pending-pro@example.com"), "Inviting studio")
        expired = self.studio(self.account("expired-pro@example.com"), "Expired studio")
        self.invite(pending, self.user.email.upper())
        self.invite(expired, self.user.email, expires=self.now - timedelta(days=1))
        self.invite(self.foreign, "not-me@example.com")
        response = self.client.get(self.url)
        self.assertEqual(response.context["invitation_count"], 1)
        self.assertContains(response, "Inviting studio")
        self.assertNotContains(response, "Expired studio")
        self.assertNotContains(response, "Foreign secret")
        self.assertNotContains(response, "a" * 64)

    def test_editing_and_notification_summary_are_personal(self):
        start = self.now + timedelta(days=1)
        for title, assigned in [("My editing", True), ("Other editing", False)]:
            item = ScheduleConstraint.objects.create(studio=self.other, kind=ScheduleConstraint.Kind.EDITING,
                title=title, starts_at=start, ends_at=start+timedelta(hours=1), notes="Private editing note")
            if assigned:
                item.assigned_members.add(self.member)
        Notification.objects.create(recipient=self.user, title="Mine", message="My message")
        Notification.objects.create(recipient=self.foreign.user, title="Secret notice", message="Secret message")
        response = self.client.get(self.url)
        # Assignment creation now generates a recipient-specific notice too.
        self.assertEqual(response.context["unread_count"], 2)
        self.assertTrue(Notification.objects.filter(recipient=self.user, title="New assignment").exists())
        self.assertEqual(response.context["editing_count"], 1)
        self.assertContains(response, "My editing")
        self.assertNotContains(response, "Other editing")
        self.assertNotContains(response, "Private editing note")
        self.assertNotContains(response, "Secret notice")

    def test_personal_route_does_not_change_studio_preference(self):
        self.user.preferred_studio = self.other
        self.user.save(update_fields=["preferred_studio"])
        response = self.client.get(self.url + "?studio=" + str(self.foreign.pk))
        self.assertEqual(response.context["workspace_current"]["value"], "professional")
        self.assertNotContains(response, "Foreign secret")
        self.user.refresh_from_db()
        self.assertEqual(self.user.preferred_studio_id, self.other.pk)
        self.assertEqual(self.client.post(self.url, {}).status_code, 405)

    def test_eligibility_and_invitation_only_account(self):
        outsider = self.account("outsider-pro@example.com")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.invite(self.foreign, outsider.email)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["studios"], [])
        self.assertEqual(response.context["shoot_count"], 0)
        outsider.email_verified = False
        outsider.save(update_fields=["email_verified"])
        self.assertRedirects(self.client.get(self.url), reverse("accounts:email-verification-required"),
                             fetch_redirect_response=False)

    def test_switcher_link_visible_from_studio(self):
        response = self.client.get(studio_url(self.own, "photographer_workspace:dashboard"))
        self.assertContains(response, self.url)
        self.assertContains(response, "My Professional Space")

    def test_professional_overview_uses_shared_shell_and_navigation(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "photographer_workspace/professional_base.html")
        self.assertContains(response, 'aria-label="Professional Space navigation"')
        self.assertContains(response, 'href="' + self.url + '" aria-current="page"')
        self.assertContains(response, reverse("accounts:professional-schedule"))
        self.assertContains(response, reverse("accounts:professional-assignments"))

    def test_professional_overview_has_clean_card_spacing_and_shared_wordmark(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="lumis-company-logo" alt="LumisPixel"')
        self.assertNotContains(response, "Your work at a glance")
        self.assertNotContains(response, "Personal assignments, studio connections and updates.")
        self.assertContains(response, "Upcoming shoots")
        self.assertContains(response, "Quick actions")

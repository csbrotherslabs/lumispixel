from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.notifications.models import EmailDelivery
from apps.notifications.email_delivery import deliver_email
from apps.dashboard.models import StudioInvitationEvent, StudioMembership, StudioMembershipEvent


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class TeamInvitationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com", password="password123",
                                              first_name="Studio", last_name="Owner", primary_role=User.PrimaryRole.PHOTOGRAPHER, onboarding_completed=True,
                                              account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.studio = PhotographerProfile.objects.create(user=self.owner, display_name="Northlight Studio", onboarding_completed=True)
        self.client.force_login(self.owner)
        self.invite_url = reverse("photographer_workspace:invite_member")
        self.payload = {"first_name": "Avery", "last_name": "Stone", "email": "  AVERY@Example.COM ",
                        "role": "photographer", "primary_location": "Downtown", "phone": "+1 555 123 4567",
                        "specialties": "Portraits", "message": "Welcome aboard"}

    def _deliver_invitation(self, invitation):
        delivery = EmailDelivery.objects.get(lifecycle_kind="studio.invite",
            lifecycle_context__membership_id=invitation.pk,
            lifecycle_context__digest=invitation.invitation_token_digest)
        self.assertTrue(delivery.sensitive)
        self.assertTrue(deliver_email(delivery.pk))

    def test_send_normalizes_email_limits_role_and_records_audit(self):
        response = self.client.post(self.invite_url, self.payload)
        self.assertRedirects(response, reverse("photographer_workspace:team_members"))
        invitation = StudioMembership.objects.get(studio=self.studio)
        self.assertEqual(invitation.invitation_email, "avery@example.com")
        self.assertEqual(invitation.role, StudioMembership.Role.PHOTOGRAPHER)
        self.assertTrue(invitation.invitation_token_digest)
        self.assertGreater(invitation.invitation_expires_at, invitation.invitation_sent_at)
        self.assertEqual(invitation.invitation_events.get().action, StudioInvitationEvent.Action.SENT)
        self._deliver_invitation(invitation)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Northlight Studio", mail.outbox[0].subject)
        self.assertFalse(StudioMembership.objects.filter(role="owner").exists())
        denied = self.client.post(self.invite_url, self.payload | {"email": "other@example.com", "role": "owner"})
        self.assertRedirects(denied, reverse("photographer_workspace:team_members"))
        self.assertEqual(StudioMembership.objects.count(), 1)

    def test_duplicate_pending_resend_revoke_and_studio_isolation(self):
        self.client.post(self.invite_url, self.payload)
        invitation = StudioMembership.objects.get()
        first_digest = invitation.invitation_token_digest
        self.client.post(self.invite_url, self.payload)
        self.assertEqual(StudioMembership.objects.count(), 1)
        self.client.post(reverse("photographer_workspace:invitation_action", args=[invitation.pk, "resend"]))
        invitation.refresh_from_db()
        self.assertEqual(invitation.invitation_token_digest, first_digest)
        self.assertContains(self.client.get(reverse("photographer_workspace:team_members")),
                            "Please wait one minute", status_code=200)
        invitation.invitation_sent_at = timezone.now() - timedelta(minutes=2)
        invitation.save(update_fields=["invitation_sent_at"])
        self.client.post(reverse("photographer_workspace:invitation_action", args=[invitation.pk, "resend"]))
        invitation.refresh_from_db()
        self.assertNotEqual(invitation.invitation_token_digest, first_digest)
        self.assertTrue(invitation.invitation_events.filter(action="resent", actor=self.owner).exists())

        other = User.objects.create_user(email="other-owner@example.com", password="password123",
                                         primary_role=User.PrimaryRole.PHOTOGRAPHER, onboarding_completed=True, account_status=User.AccountStatus.ACTIVE, email_verified=True)
        PhotographerProfile.objects.create(user=other, display_name="Other Studio", onboarding_completed=True)
        self.client.force_login(other)
        response = self.client.post(reverse("photographer_workspace:invitation_action", args=[invitation.pk, "revoke"]))
        self.assertEqual(response.status_code, 404)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, StudioMembership.Status.INVITED)

        self.client.force_login(self.owner)
        self.client.post(reverse("photographer_workspace:invitation_action", args=[invitation.pk, "revoke"]))
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, StudioMembership.Status.INACTIVE)
        self.assertEqual(invitation.invitation_token_digest, "")
        self.assertTrue(invitation.invitation_events.filter(action="revoked", actor=self.owner).exists())

    def test_member_profile_updates_studio_fields_but_not_identity_security(self):
        member_user = User.objects.create_user(
            email="member@example.com", password="original-password", first_name="Before", last_name="Name",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        membership = StudioMembership.objects.create(
            studio=self.studio, user=member_user, status=StudioMembership.Status.ACTIVE,
            role=StudioMembership.Role.PHOTOGRAPHER,
        )
        url = reverse("photographer_workspace:team_member_detail", args=[membership.pk])
        response = self.client.get(url)
        self.assertContains(response, "Role &amp; Access")
        self.assertContains(response, "Not configured")
        manage_url = reverse("photographer_workspace:team_member_manage", args=[membership.pk])
        response = self.client.post(manage_url, {
            "action": "save", "first_name": "Avery", "last_name": "Stone",
            "email": "hijack@example.com", "role": StudioMembership.Role.PHOTOGRAPHER,
            "password": "hijacked-password", "email_verified": "false",
            "availability": StudioMembership.Availability.AVAILABLE,
            "primary_location": "Downtown", "additional_locations": "North, South",
            "internal_title": "Lead", "internal_notes": "Trusted", "working_days": ["mon", "fri"],
            "working_hours_start": "09:00", "working_hours_end": "17:00", "time_zone": "America/New_York",
            "confirm": "yes",
        })
        self.assertRedirects(response, reverse("photographer_workspace:team_members"))
        membership.refresh_from_db(); member_user.refresh_from_db()
        self.assertEqual(member_user.email, "member@example.com")
        self.assertTrue(member_user.check_password("original-password"))
        self.assertTrue(member_user.email_verified)
        # Studio metadata updates must not modify the global account identity.
        self.assertEqual(member_user.full_name, "Before Name")
        self.assertEqual(membership.role, StudioMembership.Role.PHOTOGRAPHER)
        self.assertEqual(membership.additional_locations, ["North", "South"])
        self.assertEqual(membership.working_days, ["mon", "fri"])
        self.assertTrue(StudioMembershipEvent.objects.filter(membership=membership, actor=self.owner).exists())

    def test_member_profile_is_studio_scoped_and_validates_hours(self):
        other_owner = User.objects.create_user(email="private@example.com", password="password123",
                                               primary_role=User.PrimaryRole.PHOTOGRAPHER,
                                               account_status=User.AccountStatus.ACTIVE, email_verified=True)
        other_studio = PhotographerProfile.objects.create(user=other_owner, onboarding_completed=True)
        private = StudioMembership.objects.create(studio=other_studio, invitation_email="invite@example.com")
        self.assertEqual(self.client.get(reverse("photographer_workspace:team_member_detail", args=[private.pk])).status_code, 404)
        private_manage = reverse("photographer_workspace:team_member_manage", args=[private.pk])
        self.assertEqual(self.client.get(private_manage).status_code, 404)
        self.assertEqual(self.client.post(private_manage, {"action": "save"}).status_code, 404)
        member = StudioMembership.objects.create(studio=self.studio, invitation_email="member@example.com", role=StudioMembership.Role.PHOTOGRAPHER)
        url = reverse("photographer_workspace:team_member_manage", args=[member.pk])
        response = self.client.post(url, {"action": "save", "role": "photographer", "availability": "available",
                                          "working_hours_start": "17:00", "working_hours_end": "09:00"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "End time must be later than start time.")
        member.refresh_from_db()
        self.assertIsNone(member.working_hours_start)
        self.assertIsNone(member.working_hours_end)

    def test_accept_requires_matching_authenticated_email_and_token_is_single_use(self):
        self.client.post(self.invite_url, self.payload)
        invitation = StudioMembership.objects.get()
        self._deliver_invitation(invitation)
        token = mail.outbox[0].body.split("/team/invitations/accept/")[1].split("/")[0]
        accept_url = reverse("photographer_workspace:invitation_accept", args=[token])
        self.client.logout()
        self.assertContains(self.client.get(accept_url), "Sign in or create an account")
        unrelated = User.objects.create_user(email="unrelated@example.com", password="password123",
                                             account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.client.force_login(unrelated)
        self.assertContains(self.client.get(accept_url), "different email")
        self.assertEqual(self.client.post(accept_url, {"decision": "accept"}).status_code, 200)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, StudioMembership.Status.INVITED)
        invitee = User.objects.create_user(email="avery@example.com", password="password123",
                                           account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.client.force_login(invitee)
        self.assertContains(self.client.post(accept_url, {"decision": "accept"}), "Welcome to the studio")
        invitation.refresh_from_db()
        self.assertEqual(invitation.user, invitee)
        self.assertEqual(invitation.status, StudioMembership.Status.ACTIVE)
        self.assertEqual(invitation.invitation_token_digest, "")
        self.assertFalse(PhotographerProfile.objects.filter(user=invitee).exists())
        self.assertEqual(self.client.get(accept_url).status_code, 410)

    def test_active_member_is_not_invited_again_without_disclosing_external_accounts(self):
        member = User.objects.create_user(email="member@example.com", password="password123")
        StudioMembership.objects.create(studio=self.studio, user=member, invitation_email="member@example.com",
                                        status=StudioMembership.Status.ACTIVE)
        self.client.post(self.invite_url, self.payload | {"email": "MEMBER@example.com"})
        self.assertEqual(StudioMembership.objects.count(), 1)
        external = User.objects.create_user(email="external@example.com", password="password123")
        self.client.post(self.invite_url, self.payload | {"email": external.email})
        self.assertTrue(StudioMembership.objects.filter(invitation_email=external.email,
                                                        status=StudioMembership.Status.INVITED).exists())

    def test_unverified_invitee_cannot_accept(self):
        self.client.post(self.invite_url, self.payload)
        invitation = StudioMembership.objects.get()
        self._deliver_invitation(invitation)
        token = mail.outbox[0].body.split("/team/invitations/accept/")[1].split("/")[0]
        invitee = User.objects.create_user(email="avery@example.com", password="password123",
                                           account_status=User.AccountStatus.ACTIVE, email_verified=False)
        self.client.force_login(invitee)
        self.assertEqual(self.client.post(reverse("photographer_workspace:invitation_accept", args=[token]),
                                          {"decision": "accept"}).status_code, 403)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, StudioMembership.Status.INVITED)
        self.assertIsNone(invitation.user_id)


    def test_owner_setup_is_explicit_and_idempotent(self):
        url = reverse("photographer_workspace:team_owner_detail")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertFalse(StudioMembership.objects.filter(studio=self.studio, user=self.owner).exists())
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"action": "initialize"}).status_code, 302)
        member = StudioMembership.objects.get(studio=self.studio, user=self.owner)
        self.assertEqual(member.role, StudioMembership.Role.OWNER)
        self.assertEqual(member.status, StudioMembership.Status.ACTIVE)

    def test_manager_cannot_initialize_or_modify_owner(self):
        owner_member = StudioMembership.objects.create(studio=self.studio, user=self.owner,
            role=StudioMembership.Role.OWNER, status=StudioMembership.Status.ACTIVE)
        manager = User.objects.create_user(email="manager-security@example.com", password="password123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        StudioMembership.objects.create(studio=self.studio, user=manager,
            role=StudioMembership.Role.MANAGER, status=StudioMembership.Status.ACTIVE)
        self.client.force_login(manager)
        self.assertEqual(self.client.post(reverse("photographer_workspace:team_owner_detail"),
            {"action": "initialize"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("photographer_workspace:team_member_manage", args=[owner_member.pk]),
            {"action": "suspend", "confirm": "yes"}).status_code, 403)
        owner_member.refresh_from_db()
        self.assertEqual(owner_member.status, StudioMembership.Status.ACTIVE)

    def test_member_detail_rejects_mutations(self):
        member = StudioMembership.objects.create(studio=self.studio, invitation_email="readonly@example.com",
            role=StudioMembership.Role.PHOTOGRAPHER, primary_location="Original")
        url = reverse("photographer_workspace:team_member_detail", args=[member.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {"action": "save", "primary_location": "Changed"}).status_code, 405)
        member.refresh_from_db()
        self.assertEqual(member.primary_location, "Original")

    def test_member_management_rejects_role_changes(self):
        member = StudioMembership.objects.create(studio=self.studio, invitation_email="role@example.com",
            role=StudioMembership.Role.PHOTOGRAPHER)
        url = reverse("photographer_workspace:team_member_manage", args=[member.pk])
        for payload in ({"action": "save", "role": StudioMembership.Role.MANAGER, "availability": "available"},
                        {"action": "assign_role", "role": StudioMembership.Role.MANAGER}):
            self.assertEqual(self.client.post(url, payload).status_code, 400)
            member.refresh_from_db()
            self.assertEqual(member.role, StudioMembership.Role.PHOTOGRAPHER)
            self.assertIsNone(member.access_role_id)


    def test_existing_account_accepts_two_studios_and_suspension_is_local(self):
        from django.core.exceptions import PermissionDenied
        from apps.dashboard.access import access_for
        from apps.accounts.models import ClientProfile
        from apps.dashboard.team_invitations import issue_token

        individual = User.objects.create_user(email="avery@example.com", password="password123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        ClientProfile.objects.create(user=individual)
        other_owner = User.objects.create_user(email="second-studio@example.com", password="password123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, onboarding_completed=True,
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        other_studio = PhotographerProfile.objects.create(user=other_owner, onboarding_completed=True)
        memberships = []
        for owner, studio, role in [(self.owner, self.studio, "photographer"),
                                    (other_owner, other_studio, "studio_manager")]:
            self.client.force_login(owner)
            self.client.post(self.invite_url, self.payload | {"role": role})
            member = StudioMembership.objects.get(studio=studio, invitation_email=individual.email)
            token = issue_token(member)
            self.client.force_login(individual)
            response = self.client.post(reverse("photographer_workspace:invitation_accept", args=[token]),
                                        {"decision": "accept"})
            self.assertContains(response, "Welcome to the studio")
            member.refresh_from_db()
            self.assertEqual(member.user_id, individual.pk)
            self.assertEqual(access_for(individual, studio=studio).role, role)
            memberships.append(member)
        self.client.force_login(self.owner)
        self.client.post(reverse("photographer_workspace:team_member_manage", args=[memberships[0].pk]),
                         {"action": "suspend", "confirm": "yes"})
        with self.assertRaises(PermissionDenied):
            access_for(individual, studio=self.studio)
        self.assertEqual(access_for(individual, studio=other_studio).role, "studio_manager")
        self.assertTrue(ClientProfile.objects.filter(user=individual).exists())
        self.client.post(self.invite_url, self.payload)
        self.assertEqual(StudioMembership.objects.filter(studio=self.studio).count(), 1)
        self.client.post(reverse("photographer_workspace:team_member_manage", args=[memberships[0].pk]),
                         {"action": "reactivate", "confirm": "yes"})
        self.assertEqual(access_for(individual, studio=self.studio).role, "photographer")

    def test_pending_invitation_cannot_be_activated_by_owner(self):
        self.client.post(self.invite_url, self.payload)
        member = StudioMembership.objects.get(studio=self.studio)
        self.client.post(reverse("photographer_workspace:team_member_manage", args=[member.pk]),
                         {"action": "activate", "confirm": "yes"})
        member.refresh_from_db()
        self.assertEqual(member.status, StudioMembership.Status.INVITED)
        self.assertIsNone(member.user_id)
        self.assertTrue(member.invitation_token_digest)


    def test_explicit_workspace_context_never_falls_back_or_switches(self):
        from django.test import RequestFactory
        from django.core.exceptions import PermissionDenied
        from apps.dashboard.access import request_studio_access, available_studio_accesses

        other_owner = User.objects.create_user(email="workspace-owner@example.com", password="password123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        other = PhotographerProfile.objects.create(user=other_owner, onboarding_completed=True)
        membership = StudioMembership.objects.create(studio=other, user=self.owner,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.PHOTOGRAPHER)
        self.assertEqual({a.studio.pk for a in available_studio_accesses(self.owner)},
                         {self.studio.pk, other.pk})
        first = RequestFactory().get("/")
        first.user = self.owner
        second = RequestFactory().get("/")
        second.user = self.owner
        self.assertIsNone(request_studio_access(first, studio_id=self.studio.pk).membership)
        self.assertEqual(request_studio_access(second, studio_id=other.pk).membership.pk, membership.pk)
        with self.assertRaises(PermissionDenied):
            request_studio_access(first, studio_id=other.pk)
        membership.status = StudioMembership.Status.SUSPENDED
        membership.save(update_fields=["status"])
        third = RequestFactory().get("/")
        third.user = self.owner
        with self.assertRaises(PermissionDenied):
            request_studio_access(third, studio_id=other.pk)
        self.assertEqual([a.studio.pk for a in available_studio_accesses(self.owner)], [self.studio.pk])

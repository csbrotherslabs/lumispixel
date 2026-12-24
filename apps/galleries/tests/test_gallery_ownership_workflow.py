from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User, PhotographerProfile, ClientProfile
from apps.galleries.models import Gallery, GalleryInvitation, GalleryClientOwner, GalleryOwnershipNomination
from apps.notifications.models import Notification


@override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True)
class OwnershipWorkflowTests(TestCase):
    def setUp(self):
        self.studio = User.objects.create_user(email="studio-owner@example.com", email_verified=True,
            account_status=User.AccountStatus.ACTIVE, primary_role=User.PrimaryRole.PHOTOGRAPHER)
        profile = PhotographerProfile.objects.create(user=self.studio, slug="ownership-workflow")
        self.gallery = Gallery.objects.create(photographer=profile, name="Shared", slug="shared", status=Gallery.Status.PUBLISHED)
        self.user = User.objects.create_user(email="client-owner@example.com", email_verified=True, account_status=User.AccountStatus.ACTIVE)
        ClientProfile.objects.update_or_create(user=self.user, defaults={"onboarding_completed": True})
        self.invitation = GalleryInvitation.objects.create(gallery=self.gallery, email=self.user.email, client_name="Client")
        self.nominate = reverse("galleries:nominate_owner", args=[self.gallery.pk, self.invitation.pk])
        self.respond = reverse("galleries:respond_ownership", args=[self.invitation.pk])

    def nominate_client(self):
        self.client.force_login(self.studio)
        self.assertEqual(self.client.post(self.nominate).status_code, 302)
        self.assertTrue(GalleryOwnershipNomination.objects.filter(gallery=self.gallery, user=self.user).exists())

    def test_nomination_and_acceptance_idempotent(self):
        self.nominate_client()
        self.client.post(self.nominate)
        self.assertEqual(Notification.objects.filter(recipient=self.user, category=Notification.Category.GALLERY, title="Gallery ownership invitation", action_url=reverse("galleries:ownership_review", args=[self.invitation.pk])).count(), 1)
        self.assertFalse(GalleryClientOwner.objects.exists())
        self.client.force_login(self.user)
        for _ in range(2):
            self.assertEqual(self.client.post(self.respond, {"action": "accept"}).status_code, 302)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 1)
        self.assertEqual(GalleryClientOwner.objects.count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.studio, category=Notification.Category.GALLERY, title="Gallery ownership response", action_url=reverse("photographer_workspace:gallery_workspace", args=[self.gallery.pk]) + "?tab=client-access#invite-client").count(), 1)

    def test_decline_preserves_invitation(self):
        self.nominate_client()
        self.client.force_login(self.user)
        self.client.post(self.respond, {"action": "decline"})
        self.assertFalse(GalleryClientOwner.objects.exists())
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, GalleryInvitation.Status.PENDING)

    def test_client_cannot_nominate(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.nominate).status_code, 404)

    def test_disabled_invitation_cannot_accept(self):
        self.nominate_client()
        self.invitation.status = GalleryInvitation.Status.DISABLED
        self.invitation.save(update_fields=["status"])
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.respond, {"action": "accept"}).status_code, 404)
        self.assertFalse(GalleryClientOwner.objects.exists())

    @override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=False)
    def test_disabled_feature_rejects_mutation(self):
        self.client.force_login(self.studio)
        self.assertEqual(self.client.post(self.nominate).status_code, 404)

    def test_get_cannot_mutate(self):
        self.client.force_login(self.studio)
        self.assertEqual(self.client.get(self.nominate).status_code, 405)


    def test_remove_access_revokes_links_without_removing_gallery(self):
        from apps.galleries.models import AccessToken
        self.nominate_client()
        token, raw = AccessToken.issue(self.invitation)
        other = GalleryInvitation.objects.create(gallery=self.gallery, email="other@example.com", client_name="Other")
        other_token, _ = AccessToken.issue(other)
        self.client.force_login(self.user)
        url = reverse("galleries:remove_personal_access", args=[self.invitation.pk])
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 302)
        self.invitation.refresh_from_db()
        token.refresh_from_db()
        other_token.refresh_from_db()
        self.assertEqual(self.invitation.status, GalleryInvitation.Status.DISABLED)
        self.assertIsNotNone(token.revoked_at)
        self.assertIsNone(other_token.revoked_at)
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())
        self.assertEqual(GalleryOwnershipNomination.objects.get(gallery=self.gallery, user=self.user).status, "declined")
        self.assertEqual(self.client.get(reverse("galleries:client_account_gallery_access", args=[self.invitation.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("galleries:client_gallery_access", args=[raw])).status_code, 404)

    def test_registered_owner_cannot_remove_access(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        self.client.force_login(self.user)
        url = reverse("galleries:remove_personal_access", args=[self.invitation.pk])
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 302)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.status, GalleryInvitation.Status.PENDING)
        self.assertTrue(GalleryClientOwner.objects.filter(gallery=self.gallery, user=self.user).exists())

    def test_remove_requires_confirmation_and_recipient(self):
        self.client.force_login(self.user)
        url = reverse("galleries:remove_personal_access", args=[self.invitation.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.studio)
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 404)


    def test_relinquishment_request_retains_final_owner_and_is_idempotent(self):
        from apps.galleries.models import GalleryOwnershipRelinquishment
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        self.client.force_login(self.user)
        url = reverse("galleries:request_ownership_relinquishment", args=[self.invitation.pk])
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 302)
        self.assertEqual(GalleryOwnershipRelinquishment.objects.filter(gallery=self.gallery, user=self.user).count(), 1)
        self.assertTrue(GalleryClientOwner.objects.filter(gallery=self.gallery, user=self.user).exists())
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 0)

    def test_guest_cannot_request_relinquishment(self):
        self.client.force_login(self.user)
        url = reverse("galleries:request_ownership_relinquishment", args=[self.invitation.pk])
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 404)

    def test_relinquishment_requires_confirmation(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        self.client.force_login(self.user)
        url = reverse("galleries:request_ownership_relinquishment", args=[self.invitation.pk])
        self.assertEqual(self.client.post(url).status_code, 404)


    def _transfer_fixture(self):
        from apps.galleries.models import GalleryOwnershipTransfer
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        replacement = User.objects.create_user(email="replacement@example.com", email_verified=True, account_status=User.AccountStatus.ACTIVE)
        ClientProfile.objects.update_or_create(user=replacement, defaults={"onboarding_completed": True})
        invited = GalleryInvitation.objects.create(gallery=self.gallery, email=replacement.email, client_name="Replacement")
        self.client.force_login(self.user)
        url = reverse("galleries:propose_ownership_transfer", args=[self.invitation.pk])
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"confirm": "yes", "replacement_email": replacement.email}).status_code, 302)
        transfer = GalleryOwnershipTransfer.objects.get(request__gallery=self.gallery)
        return replacement, transfer, reverse("galleries:respond_ownership_transfer", args=[invited.pk, transfer.pk])

    def test_transfer_acceptance_preserves_roster(self):
        replacement, transfer, url = self._transfer_fixture()
        self.client.force_login(replacement)
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"action": "accept"}).status_code, 302)
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, "accepted")
        self.assertEqual(list(GalleryClientOwner.objects.filter(gallery=self.gallery).values_list("user_id", flat=True)), [self.user.pk])
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 0)

    def test_transfer_decline_preserves_roster(self):
        replacement, transfer, url = self._transfer_fixture()
        self.client.force_login(replacement)
        self.client.post(url, {"action": "decline"})
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, "declined")
        self.assertEqual(GalleryClientOwner.objects.filter(gallery=self.gallery).count(), 1)

    def test_stale_transfer_rejected(self):
        replacement, transfer, url = self._transfer_fixture()
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=1)
        self.client.force_login(replacement)
        self.assertEqual(self.client.post(url, {"action": "accept"}).status_code, 404)

    def test_wrong_recipient_cannot_respond(self):
        replacement, transfer, url = self._transfer_fixture()
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(url, {"action": "accept"}).status_code, 404)

    def test_guest_cannot_propose_transfer(self):
        self.client.force_login(self.user)
        url = reverse("galleries:propose_ownership_transfer", args=[self.invitation.pk])
        self.assertEqual(self.client.post(url, {"confirm": "yes", "replacement_email": "other@example.com"}).status_code, 404)

    def _review_transfer(self, transfer, action="approve", **overrides):
        data = {"action": action, "confirm": "yes", "transfer_id": str(transfer.pk)}
        data.update(overrides)
        url = reverse("galleries:review_ownership_relinquishment", args=[self.gallery.pk, transfer.request_id])
        return self.client.post(url, data)

    def _accepted_transfer(self):
        replacement, transfer, url = self._transfer_fixture()
        self.client.force_login(replacement)
        self.assertEqual(self.client.post(url, {"action": "accept"}).status_code, 302)
        transfer.refresh_from_db()
        return replacement, transfer

    def test_governed_execution_atomic_and_replay_safe(self):
        from apps.galleries.models import AccessToken, GalleryActivity, GalleryOwnershipRelinquishment

        replacement, transfer = self._accepted_transfer()
        token, _ = AccessToken.issue(self.invitation)
        self.client.force_login(self.studio)
        for _ in range(2):
            self.assertEqual(self._review_transfer(transfer).status_code, 302)
        transfer.request.refresh_from_db()
        self.gallery.refresh_from_db()
        self.invitation.refresh_from_db()
        token.refresh_from_db()
        self.assertEqual(transfer.request.status, GalleryOwnershipRelinquishment.Status.EXECUTED)
        self.assertEqual(transfer.request.closed_by_id, self.studio.pk)
        self.assertIsNotNone(transfer.request.closed_at)
        self.assertEqual(self.gallery.ownership_revision, 1)
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [replacement.pk])
        self.assertEqual(self.invitation.status, GalleryInvitation.Status.PENDING)
        self.assertIsNone(token.revoked_at)
        self.assertEqual(GalleryActivity.objects.filter(gallery=self.gallery, title="Ownership relinquishment executed").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=replacement, title="Gallery ownership review update").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.user, title="Gallery ownership review update").count(), 1)

    def test_pending_or_declined_replacement_cannot_be_executed(self):
        replacement, transfer, url = self._transfer_fixture()
        self.client.force_login(self.studio)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        self.client.force_login(replacement)
        self.assertEqual(self.client.post(url, {"action": "decline"}).status_code, 302)
        self.client.force_login(self.studio)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 0)
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [self.user.pk])

    def test_stale_review_and_changed_recipient_access_rejected(self):
        replacement, transfer = self._accepted_transfer()
        self.client.force_login(self.studio)
        GalleryInvitation.objects.filter(gallery=self.gallery, email=replacement.email).update(status=GalleryInvitation.Status.DISABLED)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        GalleryInvitation.objects.filter(gallery=self.gallery, email=replacement.email).update(status=GalleryInvitation.Status.PENDING)
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=1)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        self.assertTrue(self.gallery.client_owners.filter(user=self.user).exists())
        self.assertFalse(self.gallery.client_owners.filter(user=replacement).exists())

    def test_review_is_independent_scoped_and_confirmed(self):
        replacement, transfer = self._accepted_transfer()
        for actor in (self.user, replacement):
            self.client.force_login(actor)
            self.assertEqual(self._review_transfer(transfer).status_code, 404)
        other = User.objects.create_user(email="other-studio@example.com", email_verified=True,
            account_status=User.AccountStatus.ACTIVE, primary_role=User.PrimaryRole.PHOTOGRAPHER)
        PhotographerProfile.objects.create(user=other, slug="other-owner")
        self.client.force_login(other)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        self.client.force_login(self.studio)
        self.assertEqual(self._review_transfer(transfer, confirm="").status_code, 404)
        self.assertEqual(self._review_transfer(transfer, transfer_id="").status_code, 404)
        self.assertEqual(self.client.get(reverse("galleries:review_ownership_relinquishment",
                         args=[self.gallery.pk, transfer.request_id])).status_code, 405)
        self.assertTrue(self.gallery.client_owners.filter(user=self.user).exists())

    def test_owner_withdrawal_closes_consent_and_allows_new_request(self):
        from apps.galleries.models import GalleryOwnershipRelinquishment, GalleryOwnershipTransfer
        replacement, transfer = self._accepted_transfer()
        self.client.force_login(self.user)
        url = reverse("galleries:withdraw_ownership_relinquishment", args=[self.invitation.pk, transfer.request_id])
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 302)
        transfer.request.refresh_from_db()
        self.assertEqual(transfer.request.status, GalleryOwnershipRelinquishment.Status.WITHDRAWN)
        self.client.force_login(self.studio)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        self.client.force_login(self.user)
        propose = reverse("galleries:propose_ownership_transfer", args=[self.invitation.pk])
        self.assertEqual(self.client.post(propose, {"confirm": "yes", "replacement_email": replacement.email}).status_code, 302)
        self.assertEqual(GalleryOwnershipTransfer.objects.filter(request__gallery=self.gallery).count(), 2)
        self.assertEqual(GalleryOwnershipRelinquishment.objects.filter(gallery=self.gallery, status="pending").count(), 1)
        self.assertTrue(self.gallery.client_owners.filter(user=self.user).exists())

    def test_replacement_withdraws_accepted_consent(self):
        replacement, transfer = self._accepted_transfer()
        invite = GalleryInvitation.objects.get(gallery=self.gallery, email=replacement.email)
        url = reverse("galleries:withdraw_ownership_relinquishment", args=[invite.pk, transfer.request_id])
        self.client.force_login(replacement)
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 302)
        self.client.force_login(self.studio)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        transfer.request.refresh_from_db()
        self.assertEqual(transfer.request.status, "withdrawn")
        self.assertEqual(transfer.request.closed_by_id, replacement.pk)
        self.assertTrue(self.gallery.client_owners.filter(user=self.user).exists())

    def test_rejection_is_terminal_and_idempotent(self):
        replacement, transfer = self._accepted_transfer()
        self.client.force_login(self.studio)
        for _ in range(2):
            self.assertEqual(self._review_transfer(transfer, "reject").status_code, 302)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        transfer.request.refresh_from_db()
        self.assertEqual(transfer.request.status, "rejected")
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 0)
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [self.user.pk])

    def test_final_owner_blocked_without_replacement(self):
        from apps.galleries.models import GalleryOwnershipRelinquishment
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        self.client.force_login(self.user)
        self.client.post(reverse("galleries:request_ownership_relinquishment", args=[self.invitation.pk]), {"confirm": "yes"})
        record = GalleryOwnershipRelinquishment.objects.get(gallery=self.gallery)
        url = reverse("galleries:review_ownership_relinquishment", args=[self.gallery.pk, record.pk])
        self.client.force_login(self.studio)
        data = {"action": "approve", "confirm": "yes", "transfer_id": ""}
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.assertTrue(self.gallery.client_owners.filter(user=self.user).exists())

    def test_coowner_can_relinquish_when_another_eligible_owner_remains(self):
        from apps.galleries.models import GalleryOwnershipRelinquishment
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        other = User.objects.create_user(email="coowner@example.com", email_verified=True, account_status=User.AccountStatus.ACTIVE)
        ClientProfile.objects.update_or_create(user=other, defaults={"onboarding_completed": True})
        GalleryInvitation.objects.create(gallery=self.gallery, email=other.email, client_name="Coowner")
        GalleryClientOwner.objects.create(gallery=self.gallery, user=other)
        self.client.force_login(self.user)
        self.client.post(reverse("galleries:request_ownership_relinquishment", args=[self.invitation.pk]), {"confirm": "yes"})
        record = GalleryOwnershipRelinquishment.objects.get(gallery=self.gallery)
        url = reverse("galleries:review_ownership_relinquishment", args=[self.gallery.pk, record.pk])
        self.client.force_login(self.studio)
        self.assertEqual(self.client.post(url, {"action": "approve", "confirm": "yes", "transfer_id": ""}).status_code, 302)
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [other.pk])

    def test_execution_rolls_back_if_audit_fails(self):
        from unittest.mock import patch
        replacement, transfer = self._accepted_transfer()
        self.client.force_login(self.studio)
        with patch("apps.galleries.ownership_views.log_gallery_activity", side_effect=RuntimeError("synthetic audit failure")):
            with self.assertRaises(RuntimeError):
                self._review_transfer(transfer)
        transfer.request.refresh_from_db()
        self.gallery.refresh_from_db()
        self.assertEqual(transfer.request.status, "pending")
        self.assertEqual(self.gallery.ownership_revision, 0)
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [self.user.pk])
        self.assertFalse(Notification.objects.filter(recipient=replacement, title="Gallery ownership review update").exists())

    @override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=False)
    def test_governance_feature_default_off(self):
        from apps.galleries.models import GalleryOwnershipRelinquishment
        record = GalleryOwnershipRelinquishment.objects.create(gallery=self.gallery, user=self.user, ownership_revision=0)
        self.client.force_login(self.studio)
        url = reverse("galleries:review_ownership_relinquishment", args=[self.gallery.pk, record.pk])
        self.assertEqual(self.client.post(url, {"action": "approve", "confirm": "yes"}).status_code, 404)
        self.client.force_login(self.user)
        url = reverse("galleries:withdraw_ownership_relinquishment", args=[self.invitation.pk, record.pk])
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 404)


    def _erasure_intake(self, user):
        from apps.internal_ops.iw13_governance import submit_privacy_request
        from apps.internal_ops.models import SupportTicket
        ticket = SupportTicket.objects.create(requester=user, category="account",
            subject="Account erasure", description="Review requested.")
        return submit_privacy_request(user, kind="account_erasure", ticket_id=ticket.pk)

    def test_account_erasure_blocks_pending_nomination_acceptance(self):
        self.nominate_client()
        self._erasure_intake(self.user)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.respond, {"action": "accept"}).status_code, 404)
        self.assertFalse(GalleryClientOwner.objects.filter(user=self.user).exists())
        self.assertEqual(self.client.post(self.respond, {"action": "decline"}).status_code, 302)

    def test_erasure_pending_replacement_cannot_accept_or_execute(self):
        replacement, transfer, url = self._transfer_fixture()
        self.client.force_login(replacement)
        self.assertEqual(self.client.post(url, {"action": "accept"}).status_code, 302)
        self._erasure_intake(replacement)
        self.client.force_login(self.studio)
        self.assertEqual(self._review_transfer(transfer).status_code, 404)
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [self.user.pk])
        self.client.force_login(replacement)
        self.assertEqual(self.client.post(url, {"action": "accept"}).status_code, 404)

    def test_owner_erasure_request_allows_governed_outgoing_transfer(self):
        replacement, transfer = self._accepted_transfer()
        self._erasure_intake(self.user)
        self.client.force_login(self.studio)
        self.assertEqual(self._review_transfer(transfer).status_code, 302)
        self.assertEqual(list(self.gallery.client_owners.values_list("user_id", flat=True)), [replacement.pk])
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())



@override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True)
class OwnershipReviewConcurrencyTests(TransactionTestCase):
    def setUp(self):
        from apps.billing.models import Plan
        from apps.internal_ops.models import Department

        # TransactionTestCase flushes migration-seeded rows between tests.
        # Restore the real billing and governance prerequisites for each race.
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})

    @skipUnlessDBFeature("has_select_for_update")
    def test_approval_and_withdrawal_serialize_on_gallery(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections
        from apps.galleries.models import GalleryOwnershipRelinquishment, GalleryOwnershipTransfer

        studio = User.objects.create_user(email="race-studio@example.com", email_verified=True,
            account_status=User.AccountStatus.ACTIVE, primary_role=User.PrimaryRole.PHOTOGRAPHER)
        profile = PhotographerProfile.objects.create(user=studio, slug="race-studio")
        gallery = Gallery.objects.create(photographer=profile, name="Race", slug="race", status=Gallery.Status.PUBLISHED)
        owner = User.objects.create_user(email="race-owner@example.com", email_verified=True, account_status=User.AccountStatus.ACTIVE)
        replacement = User.objects.create_user(email="race-replacement@example.com", email_verified=True, account_status=User.AccountStatus.ACTIVE)
        for participant in (owner, replacement):
            ClientProfile.objects.update_or_create(user=participant, defaults={"onboarding_completed": True})
            GalleryInvitation.objects.create(gallery=gallery, email=participant.email, client_name="Client")
        invitation = GalleryInvitation.objects.get(gallery=gallery, email=owner.email)
        GalleryClientOwner.objects.create(gallery=gallery, user=owner)
        record = GalleryOwnershipRelinquishment.objects.create(gallery=gallery, user=owner, ownership_revision=0)
        transfer = GalleryOwnershipTransfer.objects.create(request=record, replacement=replacement,
            status=GalleryOwnershipTransfer.Status.ACCEPTED, responded_at=timezone.now())
        review_url = reverse("galleries:review_ownership_relinquishment", args=[gallery.pk, record.pk])
        withdraw_url = reverse("galleries:withdraw_ownership_relinquishment", args=[invitation.pk, record.pk])
        barrier = Barrier(2, timeout=15)

        def post(actor_id, url, data):
            close_old_connections()
            try:
                client = Client()
                client.force_login(User.objects.get(pk=actor_id))
                barrier.wait()
                return client.post(url, data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            approval = pool.submit(post, studio.pk, review_url,
                                   {"action": "approve", "confirm": "yes", "transfer_id": str(transfer.pk)})
            withdrawal = pool.submit(post, owner.pk, withdraw_url, {"confirm": "yes"})
            responses = [approval.result(timeout=30), withdrawal.result(timeout=30)]
        self.assertCountEqual(responses, [302, 404])
        record.refresh_from_db()
        gallery.refresh_from_db()
        roster = list(gallery.client_owners.values_list("user_id", flat=True))
        if record.status == GalleryOwnershipRelinquishment.Status.EXECUTED:
            self.assertEqual(roster, [replacement.pk])
            self.assertEqual(gallery.ownership_revision, 1)
        else:
            self.assertEqual(record.status, GalleryOwnershipRelinquishment.Status.WITHDRAWN)
            self.assertEqual(roster, [owner.pk])
            self.assertEqual(gallery.ownership_revision, 0)

    @skipUnlessDBFeature("has_select_for_update")
    def test_erasure_intake_and_nomination_acceptance_serialize(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections
        from apps.accounts.erasure import assess_account_erasure
        from apps.internal_ops.iw13_governance import submit_privacy_request
        from apps.internal_ops.models import SupportTicket

        studio = User.objects.create_user(email="erasure-race-studio@example.test", email_verified=True,
            account_status=User.AccountStatus.ACTIVE, primary_role=User.PrimaryRole.PHOTOGRAPHER)
        profile = PhotographerProfile.objects.create(user=studio, slug="erasure-race")
        gallery = Gallery.objects.create(photographer=profile, name="Race", slug="race", status=Gallery.Status.PUBLISHED)
        user = User.objects.create_user(email="erasure-race-client@example.test", email_verified=True,
            account_status=User.AccountStatus.ACTIVE)
        ClientProfile.objects.update_or_create(user=user, defaults={"onboarding_completed": True})
        invitation = GalleryInvitation.objects.create(gallery=gallery, email=user.email, client_name="Client")
        GalleryOwnershipNomination.objects.create(gallery=gallery, user=user, nominated_by=studio)
        ticket = SupportTicket.objects.create(requester=user, category="account", subject="Erasure", description="Review")
        barrier = Barrier(2, timeout=15)

        def intake():
            close_old_connections()
            try:
                actor = User.objects.get(pk=user.pk)
                barrier.wait()
                return submit_privacy_request(actor, kind="account_erasure", ticket_id=ticket.pk)
            finally:
                connections.close_all()

        def accept():
            close_old_connections()
            try:
                client = Client()
                client.force_login(User.objects.get(pk=user.pk))
                barrier.wait()
                return client.post(reverse("galleries:respond_ownership", args=[invitation.pk]),
                                   {"action": "accept"}).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            intake_result = executor.submit(intake)
            accept_result = executor.submit(accept)
            self.assertIsNotNone(intake_result.result(timeout=30))
            status = accept_result.result(timeout=30)
        self.assertIn(status, (302, 404))
        gallery.refresh_from_db()
        expected = 1 if status == 302 else 0
        self.assertEqual(assess_account_erasure(user).client_ownerships, expected)
        self.assertEqual(gallery.ownership_revision, expected)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

from django.test import TestCase, override_settings
from django.urls import reverse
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
        self.assertEqual(Notification.objects.filter(recipient=self.studio, category=Notification.Category.GALLERY, title="Gallery ownership response", action_url=reverse("galleries:ownership_roster", args=[self.gallery.pk])).count(), 1)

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

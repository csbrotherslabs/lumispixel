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

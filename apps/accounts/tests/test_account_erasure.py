from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.erasure import assess_account_erasure
from apps.accounts.models import PhotographerProfile, User
from apps.galleries.models import (AccessToken, Gallery, GalleryClientOwner,
    GalleryInvitation, GalleryOwnershipRelinquishment, GalleryOwnershipTransfer)


class AccountErasureInterlockTests(TestCase):
    def setUp(self):
        self.studio = User.objects.create_user(email="erasure-studio@example.test",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.profile = PhotographerProfile.objects.create(user=self.studio, slug="erasure-studio")
        self.gallery = Gallery.objects.create(photographer=self.profile, name="Shared", slug="shared")
        self.user = User.objects.create_user(email="erasure-client@example.test",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.other = User.objects.create_user(email="erasure-other@example.test",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)

    def test_photographer_user_and_profile_delete_cannot_cascade_gallery(self):
        for target in (self.profile, self.studio):
            with self.assertRaises(ProtectedError), transaction.atomic():
                target.delete()
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.studio.pk).exists())

    def test_bulk_photographer_delete_cannot_cascade_gallery(self):
        with self.assertRaises(ProtectedError), transaction.atomic():
            User.objects.filter(pk=self.studio.pk).delete()
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())

    def test_email_invitation_and_token_protect_guest_hard_delete(self):
        invite = GalleryInvitation.objects.create(gallery=self.gallery,
            email=self.user.email.upper(), client_name="Guest")
        token, _ = AccessToken.issue(invite)
        with self.assertRaises(ProtectedError), transaction.atomic():
            User.objects.filter(pk=self.user.pk).delete()
        invite.status = GalleryInvitation.Status.DISABLED
        invite.save(update_fields=["status"])
        with self.assertRaises(ProtectedError), transaction.atomic():
            self.user.delete()
        token.refresh_from_db()
        self.assertIsNone(token.revoked_at)
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())

    def test_unrelated_account_deletion_is_not_globally_disabled(self):
        GalleryInvitation.objects.create(gallery=self.gallery, email=self.other.email, client_name="Other")
        user_id = self.user.pk
        self.user.delete()
        self.assertFalse(User.objects.filter(pk=user_id).exists())
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())

    def test_dependency_counts_respect_subject_and_final_owner(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        invite = GalleryInvitation.objects.create(gallery=self.gallery, email=self.user.email, client_name="Owner")
        AccessToken.issue(invite)
        record = GalleryOwnershipRelinquishment.objects.create(gallery=self.gallery, user=self.user, ownership_revision=0)
        GalleryOwnershipTransfer.objects.create(request=record, replacement=self.other)
        counts = assess_account_erasure(self.user)
        self.assertEqual(counts.client_ownerships, 1)
        self.assertEqual(counts.final_client_ownerships, 1)
        self.assertEqual(counts.pending_ownership_requests, 1)
        self.assertEqual(counts.active_invitations, 1)
        self.assertEqual(counts.unrevoked_tokens, 1)
        self.assertEqual(assess_account_erasure(self.other).pending_ownership_requests, 1)
        self.assertEqual(assess_account_erasure(self.other).unrevoked_tokens, 0)
        self.assertEqual(assess_account_erasure(self.studio).studio_galleries, 1)
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        self.assertEqual(assess_account_erasure(self.user).final_client_ownerships, 0)

    def test_history_protects_former_owner_and_replacement(self):
        record = GalleryOwnershipRelinquishment.objects.create(gallery=self.gallery, user=self.user,
            ownership_revision=0, status=GalleryOwnershipRelinquishment.Status.WITHDRAWN)
        GalleryOwnershipTransfer.objects.create(request=record, replacement=self.other)
        for target in (self.user, self.other):
            self.assertEqual(assess_account_erasure(target).ownership_history, 1)
            with self.assertRaises(ProtectedError), transaction.atomic():
                target.delete()

    def test_self_service_settings_links_to_existing_privacy_intake(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.user)
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:account-settings"))
        self.assertContains(response, "Account erasure")
        self.assertContains(response, reverse("support_help_center"))
        self.assertEqual(response.context["erasure_dependencies"].client_ownerships, 1)
        self.assertTrue(GalleryClientOwner.objects.filter(gallery=self.gallery, user=self.user).exists())

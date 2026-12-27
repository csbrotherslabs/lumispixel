from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from apps.accounts.models import PhotographerProfile, User, ClientProfile
from apps.galleries.models import Gallery, GalleryClientOwner, GalleryInvitation
from apps.galleries.ownership import is_verified_client_owner, owner_ids


class GalleryOwnershipTests(TestCase):
    def setUp(self):
        studio_user = User.objects.create_user(email="ownership-studio@example.com", email_verified=True,
                                               primary_role=User.PrimaryRole.PHOTOGRAPHER)
        studio = PhotographerProfile.objects.create(user=studio_user, slug="ownership-studio")
        self.gallery = Gallery.objects.create(photographer=studio, name="Shared", slug="shared")
        self.other = Gallery.objects.create(photographer=studio, name="Other", slug="other")
        self.a = User.objects.create_user(email="owner-a@example.com", email_verified=True)
        self.b = User.objects.create_user(email="owner-b@example.com", email_verified=True)
        ClientProfile.objects.get_or_create(user=self.a)
        ClientProfile.objects.get_or_create(user=self.b)

    def test_invitation_does_not_confer_ownership(self):
        GalleryInvitation.objects.create(gallery=self.gallery, email=self.a.email, client_name="Guest")
        self.assertFalse(is_verified_client_owner(self.gallery, self.a))
        self.assertEqual(owner_ids(self.gallery), frozenset())

    def test_multiple_owners_and_gallery_isolation(self):
        for user in (self.a, self.b):
            GalleryClientOwner.objects.create(gallery=self.gallery, user=user)
        self.assertEqual(owner_ids(self.gallery), {self.a.pk, self.b.pk})
        self.assertTrue(is_verified_client_owner(self.gallery, self.a))
        self.assertFalse(is_verified_client_owner(self.other, self.a))

    def test_duplicate_ownership_rejected(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.a)
        with self.assertRaises(IntegrityError), transaction.atomic():
            GalleryClientOwner.objects.create(gallery=self.gallery, user=self.a)

    def test_unverified_owner_remains_in_quorum(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.a)
        self.a.email_verified = False
        self.a.save(update_fields=["email_verified"])
        self.assertFalse(is_verified_client_owner(self.gallery, self.a))
        self.assertEqual(owner_ids(self.gallery), {self.a.pk})

    def test_account_deletion_cannot_silently_reduce_quorum(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.a)
        with self.assertRaises(ProtectedError):
            self.a.delete()
        self.assertEqual(owner_ids(self.gallery), {self.a.pk})

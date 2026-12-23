"""Shared synthetic fixtures for the gallery deletion regression and live browser suites."""
from uuid import uuid4

from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from .models import Gallery, GalleryClientOwner, GalleryDeletionRequest, GalleryInvitation


class DeletionFixtures:
    def setUp(self):
        self.studio = User.objects.create_user(email="studio@example.test", email_verified=True,
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status=User.AccountStatus.ACTIVE)
        profile = PhotographerProfile.objects.create(user=self.studio, slug="deletion-studio")
        self.gallery = Gallery.objects.create(photographer=profile, name="Shared", slug="shared",
            status=Gallery.Status.PUBLISHED)
        self.owner, self.invite = self.participant("owner")
        self.other, self.second = self.participant("other")
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.owner)
        self.client.force_login(self.owner)
        self.url = reverse("galleries:request_gallery_deletion", args=[self.invite.pk])
        self.data = {"confirm": "yes", "ownership_revision": "0", "submission_id": str(uuid4())}

    def participant(self, name):
        user = User.objects.create_user(email=name + "@example.test", email_verified=True,
            account_status=User.AccountStatus.ACTIVE)
        ClientProfile.objects.update_or_create(user=user, defaults={"onboarding_completed": True})
        return user, GalleryInvitation.objects.create(gallery=self.gallery, email=user.email, client_name=name)

    def submit(self):
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        return GalleryDeletionRequest.objects.get(pk=response.json()["request_id"])


    def add_original(self):
        from apps.galleries.models import GalleryPhoto
        key = f"galleries/{self.gallery.photographer_id}/{self.gallery.pk}/originals/owned.jpg"
        GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.gallery.photographer,
            file=key, original_name="owned.jpg", file_size=10, status=GalleryPhoto.Status.COMPLETED)
        return key

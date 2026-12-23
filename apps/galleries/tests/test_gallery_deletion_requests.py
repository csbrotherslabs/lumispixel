from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from apps.galleries.models import (
    Gallery, GalleryActivity, GalleryClientOwner, GalleryDeletionEvent, GalleryDeletionRequest,
    GalleryInvitation, GalleryOwnershipNomination, GalleryStorageDeletion,
)


@override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True, GALLERY_DELETION_REQUESTS_ENABLED=True)
class GalleryDeletionRequestTests(TestCase):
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

    def test_complete_roster_and_retry_without_deletion(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        User.objects.filter(pk=self.other.pk).update(email_verified=False)
        row = self.submit()
        self.assertEqual(row.pk, self.submit().pk)
        self.assertEqual(row.owner_snapshot, sorted(map(str, [self.owner.pk, self.other.pk])))
        self.assertEqual(row.status, "pending")
        self.assertEqual(row.events.get().actor_id, self.owner.pk)
        self.assertEqual(GalleryActivity.objects.filter(gallery=self.gallery, title="Gallery deletion request opened").count(), 1)
        self.gallery.refresh_from_db()
        self.assertIsNone(self.gallery.deleted_at)
        self.assertEqual(self.gallery.ownership_revision, 0)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_gates_and_confirmation(self):
        for flag in ("GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", "GALLERY_DELETION_REQUESTS_ENABLED"):
            with self.settings(**{flag: False}):
                self.assertEqual(self.client.post(self.url, self.data).status_code, 404)
        for change in ({"confirm": ""}, {"submission_id": "invalid"}, {"ownership_revision": "1"}):
            self.assertEqual(self.client.post(self.url, self.data | change).status_code, 404)
        self.assertFalse(GalleryDeletionRequest.objects.exists())

    def test_method_authentication_and_csrf(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        self.assertEqual(strict.post(self.url, self.data).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(self.url, self.data).status_code, 302)
        self.assertFalse(GalleryDeletionRequest.objects.exists())

    def test_foreign_invitation_guest_and_empty_roster_denied(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 404)
        guest_url = reverse("galleries:request_gallery_deletion", args=[self.second.pk])
        self.assertEqual(self.client.post(guest_url, self.data).status_code, 404)
        self.gallery.client_owners.all().delete()
        self.assertEqual(self.client.post(guest_url, self.data).status_code, 404)
        self.assertFalse(GalleryDeletionRequest.objects.exists())

    def test_disabled_invitation_denied(self):
        GalleryInvitation.objects.filter(pk=self.invite.pk).update(status=GalleryInvitation.Status.DISABLED)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 404)

    def test_only_requester_can_withdraw_and_replay_cannot_reopen(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        row = self.submit()
        self.client.force_login(self.other)
        url = reverse("galleries:withdraw_gallery_deletion", args=[self.second.pk, row.pk])
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 404)
        self.client.force_login(self.owner)
        url = reverse("galleries:withdraw_gallery_deletion", args=[self.invite.pk, row.pk])
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"confirm": "yes"}).status_code, 200)
        self.assertEqual(self.submit().status, "withdrawn")
        self.assertEqual(row.events.count(), 2)
        self.data["submission_id"] = str(uuid4())
        self.assertNotEqual(self.submit().pk, row.pk)

    def test_pending_conflict_and_database_uniqueness(self):
        row = self.submit()
        self.data["submission_id"] = str(uuid4())
        self.assertEqual(self.client.post(self.url, self.data).status_code, 409)
        row.pk = None
        row.submission_id = uuid4()
        with self.assertRaises(IntegrityError), transaction.atomic():
            row.save(force_insert=True)

    def test_nomination_acceptance_invalidates_request(self):
        row = self.submit()
        GalleryOwnershipNomination.objects.create(gallery=self.gallery, user=self.other, nominated_by=self.studio)
        self.client.force_login(self.other)
        response = self.client.post(reverse("galleries:respond_ownership", args=[self.second.pk]), {"action": "accept"})
        self.assertEqual(response.status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.status, "stale")
        self.assertIsNotNone(row.closed_at)
        self.assertTrue(row.events.filter(kind="stale", actor_id=None).exists())

    def test_activity_failure_rolls_back_request_and_event(self):
        with patch("apps.galleries.deletion_requests.log_gallery_activity", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url, self.data)
        self.assertFalse(GalleryDeletionRequest.objects.exists())
        self.assertFalse(GalleryDeletionEvent.objects.exists())

    def test_evidence_survives_gallery_cascade(self):
        row = self.submit()
        public_id = self.gallery.public_id
        self.gallery.delete()
        row.refresh_from_db()
        self.assertIsNone(row.gallery_id)
        self.assertEqual(row.gallery_public_id, public_id)
        self.assertEqual(row.events.get().kind, "opened")

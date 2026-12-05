from unittest.mock import patch

from django.core.exceptions import SuspiciousFileOperation
from django.test import TestCase, override_settings

from apps.accounts.models import PhotographerProfile, User
from apps.clients.models import Client, Lead, ClientTask
from apps.dashboard.access import access_for, scope_leads, scope_client_tasks
from apps.dashboard.models import StudioMembership
from apps.galleries.models import Gallery, GalleryPhoto, GalleryStorageDeletion
from apps.galleries.storage_cleanup import enqueue_storage_deletions, process_storage_deletions


class TenantInfrastructureTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user(email="infra-owner@example.com", password="password123", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        other = User.objects.create_user(email="infra-other@example.com", password="password123", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.owner = owner
        self.studio = PhotographerProfile.objects.create(user=owner, onboarding_completed=True)
        self.other = PhotographerProfile.objects.create(user=other, onboarding_completed=True)
        self.gallery = Gallery.objects.create(photographer=self.studio, name="Original", slug="original")
        self.foreign_gallery = Gallery.objects.create(photographer=self.other, name="Foreign", slug="foreign")
        self.foreign_key = f"galleries/{self.other.pk}/{self.foreign_gallery.pk}/originals/photo.jpg"

    def test_foreign_key_is_never_signed_or_opened(self):
        photo = GalleryPhoto(gallery=self.gallery, photographer=self.studio, file=self.foreign_key)
        with patch("apps.galleries.models.signed_media_url") as sign, patch.object(photo.file.storage, "open") as read:
            self.assertEqual(photo.thumbnail_url, "")
            self.assertEqual(photo.original_delivery_url, "")
            with self.assertRaises(SuspiciousFileOperation):
                photo.open_owned_file()
            sign.assert_not_called()
            read.assert_not_called()

    @override_settings(GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_cleanup_rejects_mismatched_studio_identity(self):
        key = "private/dev/" + self.foreign_key
        with self.assertRaises(SuspiciousFileOperation):
            enqueue_storage_deletions([{"storage_backend": "b2", "object_key": key,
                "photographer_id": self.studio.pk, "gallery_id": self.gallery.pk}])
        self.assertFalse(GalleryStorageDeletion.objects.exists())
        # Even persisted malformed cleanup records cannot reach storage.
        row = GalleryStorageDeletion.objects.create(storage_backend="b2", object_key=key,
            photographer_id=self.studio.pk, gallery_id=self.gallery.pk)
        with patch("apps.galleries.storage_cleanup.delete_b2_object") as delete:
            self.assertEqual(process_storage_deletions()["failed"], 1)
            delete.assert_not_called()
        row.refresh_from_db()
        self.assertIsNone(row.completed_at)

    def test_local_cleanup_rejects_foreign_namespace(self):
        with self.assertRaises(SuspiciousFileOperation):
            enqueue_storage_deletions([{"storage_backend": "default", "object_key": self.foreign_key,
                "photographer_id": self.studio.pk, "gallery_id": self.gallery.pk}])
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    @override_settings(VISUAL_SEARCH_FACE_INDEXING_ENABLED=True,
                       VISUAL_SEARCH_SEMANTIC_ENABLED=True, VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED=True)
    def test_inconsistent_gallery_photo_cancels_indexing_and_derivatives(self):
        from apps.visual_search.models import FaceIndexJob, SemanticIndexJob
        from apps.visual_search.tasks import process_face_index_job
        from apps.visual_search.semantic_tasks import index_semantic_photo
        from apps.galleries.tasks import generate_gallery_photo_derivatives
        photo = GalleryPhoto.objects.bulk_create([GalleryPhoto(gallery=self.gallery, photographer=self.other,
            file=self.foreign_key, original_name="photo.jpg", status=GalleryPhoto.Status.COMPLETED)])[0]
        face = FaceIndexJob.objects.create(photo=photo, source_key=self.foreign_key)
        semantic = SemanticIndexJob.objects.create(photo=photo, source_key=self.foreign_key, model_version="clip-v1")
        self.assertEqual(process_face_index_job.run(face.pk), "cancelled")
        self.assertEqual(index_semantic_photo.run(semantic.pk), "cancelled")
        self.assertEqual(generate_gallery_photo_derivatives.run(photo.pk), {"skipped": True})
        face.refresh_from_db()
        semantic.refresh_from_db()
        self.assertEqual(face.status, "cancelled")
        self.assertEqual(semantic.status, "cancelled")

    def test_assigned_crm_scope_excludes_unassigned_records(self):
        member = StudioMembership.objects.create(studio=self.other, user=self.owner,
            role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)
        access = access_for(self.owner, studio=self.other)
        lead = Lead.objects.create(photographer=self.other, first_name="Private", email="private-lead@example.com")
        client = Client.objects.create(photographer=self.other, first_name="Assigned")
        client.assigned_members.add(member)
        task = ClientTask.objects.create(photographer=self.other, client=client, title="Assigned task")
        ClientTask.objects.create(photographer=self.other, lead=lead, title="Private lead task")
        self.assertFalse(scope_leads(Lead.objects.all(), access).exists())
        self.assertEqual(list(scope_client_tasks(ClientTask.objects.all(), access)), [task])
        self.assertFalse(access.allows_action("clients.unknown"))

    def test_privacy_assessment_rejects_unrelated_request(self):
        from django.urls import reverse
        from apps.visual_search.models import ClientBiometricDeletionRequest, PhotographerDeletionAssessment
        requester = User.objects.create_user(email="privacy-requester@example.com", password="password123")
        deletion = ClientBiometricDeletionRequest.objects.create(user=requester)
        self.client.force_login(self.owner)
        url = reverse("visual_search:face-review-assess", args=[deletion.pk])
        response = self.client.post(url, {"gallery_id": self.gallery.pk, "outcome": "reviewed"}, content_type="application/json")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(PhotographerDeletionAssessment.objects.filter(request=deletion).exists())

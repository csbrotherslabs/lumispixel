import io
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections, transaction
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from PIL import Image

from apps.accounts.models import PhotographerProfile, User
from apps.billing.models import Plan, PlanAllowance
from apps.dashboard.models import StudioMembership
from apps.dashboard.studio_urls import studio_url
from .models import Gallery, GalleryMultipartUpload
from .storage_quota import storage_quota


def studio_fixture():
    plan, _ = Plan.objects.update_or_create(code="free", defaults={"name": "Free", "is_active": True})
    PlanAllowance.objects.update_or_create(plan=plan, key="storage_bytes", defaults={
        "label": "Storage", "limit_type": "numeric", "value": 1000, "unit": "bytes"})
    user = User.objects.create_user(email="quota-owner@example.test", email_verified=True,
        account_status=User.AccountStatus.ACTIVE)
    studio = PhotographerProfile.objects.create(user=user, onboarding_completed=True)
    gallery = Gallery.objects.create(photographer=studio, name="Assigned", slug="quota-assigned")
    return studio, gallery


def reserve(studio, gallery, name, size):
    return GalleryMultipartUpload.objects.create(photographer=studio, gallery=gallery,
        object_key=f"private/dev/galleries/{studio.pk}/{gallery.pk}/originals/{name}.jpg",
        upload_id=name, original_name=name+".jpg", content_type="image/jpeg", file_size=size)


class StudioQuotaTests(TestCase):
    def setUp(self):
        self.studio, self.gallery = studio_fixture()
        self.hidden = Gallery.objects.create(photographer=self.studio, name="Hidden", slug="quota-hidden", storage_used=900)
        member = User.objects.create_user(email="quota-member@example.test", email_verified=True,
            account_status=User.AccountStatus.ACTIVE)
        membership = StudioMembership.objects.create(studio=self.studio, user=member,
            role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)
        self.gallery.assigned_members.add(membership)
        self.client.force_login(member)

    def test_assigned_member_cannot_bypass_studio_quota_legacy(self):
        out = io.BytesIO()
        Image.new("RGB", (2, 2)).save(out, format="JPEG")
        upload = SimpleUploadedFile("photo.jpg", out.getvalue(), content_type="image/jpeg")
        url = studio_url(self.studio, "photographer_workspace:gallery_upload_queue")
        response = self.client.post(url, {"gallery": self.gallery.pk, "files": upload})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("Not enough storage", response.json()["errors"][0]["error"])
        self.assertFalse(self.gallery.photos.exists())

    @patch("apps.dashboard.views.initiate_multipart")
    def test_multipart_includes_hidden_usage_and_reservations(self, initiate):
        reserve(self.studio, self.hidden, "pending", 80)
        url = studio_url(self.studio, "photographer_workspace:gallery_multipart_initiate")
        response = self.client.post(url, {"gallery": self.gallery.pk, "name": "photo.jpg",
            "content_type": "image/jpeg", "size": 21}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        initiate.assert_not_called()
        self.assertEqual(storage_quota(self.studio).remaining, 20)

    def test_completed_and_aborted_reservations_are_not_counted(self):
        from django.utils import timezone
        first = reserve(self.studio, self.gallery, "completed", 50)
        second = reserve(self.studio, self.gallery, "aborted", 50)
        GalleryMultipartUpload.objects.filter(pk=first.pk).update(completed_at=timezone.now())
        GalleryMultipartUpload.objects.filter(pk=second.pk).update(aborted_at=timezone.now())
        self.assertEqual(storage_quota(self.studio).remaining, 100)


@skipUnlessDBFeature("has_select_for_update")
class StorageQuotaConcurrencyTests(TransactionTestCase):
    def test_only_one_reservation_can_consume_remaining_capacity(self):
        studio, gallery = studio_fixture()
        Gallery.objects.filter(pk=gallery.pk).update(storage_used=900)
        barrier = Barrier(2, timeout=10)
        def writer(name):
            try:
                barrier.wait()
                with transaction.atomic():
                    quota = storage_quota(studio, lock=True)
                    if not quota.permits(80):
                        return False
                    reserve(studio, gallery, name, 80)
                    return True
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(writer, name) for name in ("one", "two")]
            results = [f.result(timeout=30) for f in futures]
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(storage_quota(studio).remaining, 20)

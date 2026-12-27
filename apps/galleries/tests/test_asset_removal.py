from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from apps.galleries.deletion_test_fixtures import DeletionFixtures
from apps.galleries.models import (Album, AlbumPhoto, Gallery, GalleryClientOwner, GalleryDeletionRequest,
                                   GalleryPhoto, GalleryStorageDeletion)
from apps.galleries.storage_cleanup import enqueue_storage_deletions, process_storage_deletions


FLAGS = dict(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True, GALLERY_DELETION_REQUESTS_ENABLED=True,
             GALLERY_DELETION_EXECUTION_ENABLED=True, GALLERY_ASSET_REMOVAL_ENABLED=True,
             GALLERY_STORAGE_BACKEND="b2", GALLERY_STORAGE_ENVIRONMENT="dev")


class AssetFixtures(DeletionFixtures):
    def setUp(self):
        from apps.billing.models import Plan
        from apps.internal_ops.models import Department
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        super().setUp()
        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = timezone.localdate() - timedelta(days=1)
        self.gallery.image_count = 2
        self.gallery.storage_used = 30
        self.gallery.save(update_fields=["retention_type", "retention_until", "image_count", "storage_used"])
        with patch("apps.galleries.tasks.generate_gallery_photo_derivatives.delay"):
            self.key = self.add_original()
            self.photo = self.gallery.photos.get()
            self.keep = GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.gallery.photographer,
                file=self.key.replace("owned.jpg", "keep.jpg"), original_name="keep.jpg",
                file_size=20, status=GalleryPhoto.Status.COMPLETED)
        self.album = Album.objects.create(gallery=self.gallery, name="Portraits")
        AlbumPhoto.objects.create(album=self.album, photo=self.photo)
        self.start = reverse("galleries:request_asset_removal", args=[self.invite.pk])
        self.payload = self.data | {"asset_kind": "photos", "asset_id": [self.photo.pk]}

    def open_selection(self):
        result = self.client.post(self.start, self.payload)
        self.assertEqual(result.status_code, 200)
        self.row = GalleryDeletionRequest.objects.get(pk=result.json()["request_id"])
        self.vote_url = reverse("galleries:decide_gallery_deletion", args=[self.invite.pk, self.row.pk])
        self.review_url = reverse("galleries:review_gallery_deletion", args=[self.gallery.public_id, self.row.pk])
        self.consent = {"confirm": "yes", "ownership_revision": "0", "asset_token": result.json()["asset_token"]}
        self.execute = self.consent | {"action": "execute", "retention_confirmed": "yes",
                                      "gallery_name": self.gallery.name}

    def approve(self):
        self.open_selection()
        response = self.client.post(self.vote_url, self.consent | {"decision": "approve"})
        self.assertEqual(response.json()["status"], "review")
        self.client.force_login(self.studio)


@override_settings(**FLAGS)
class AssetRemovalTests(AssetFixtures, TestCase):
    def test_removal_thumbnails_are_scoped_to_owner_and_selection(self):
        url = reverse("galleries:ownership_review", args=[self.invite.pk])

        def preview(key, *, variant):
            if key not in (self.key, self.keep.file.name):
                return "/private/cover"
            self.assertIn(variant, ("thumbnail", "preview"))
            if variant == "preview":
                return "/private/preview-a" if key == self.key else "/private/preview-b"
            return "/private/tile-a" if key == self.key else "/private/tile-b"

        with patch("apps.galleries.models.signed_media_url", side_effect=preview):
            page = self.client.get(url)
            self.assertContains(page, 'src="/private/tile-a"')
            self.assertContains(page, 'src="/private/tile-b"')
            self.assertContains(page, 'href="/private/preview-a"')
            self.assertContains(page, 'href="/private/preview-b"')
            self.assertNotContains(page, "owned.jpg")
            self.assertNotContains(page, "keep.jpg")
            self.open_selection()
            review = self.client.get(url)
            self.assertContains(review, 'src="/private/tile-a"')
            self.assertNotContains(review, 'src="/private/tile-b"')
            self.assertContains(review, 'href="/private/preview-a"')
            self.assertNotContains(review, 'href="/private/preview-b"')
            self.client.force_login(self.other)
            guest = self.client.get(reverse("galleries:ownership_review", args=[self.second.pk]))
            self.assertNotContains(guest, 'class="gd-preview"')

    def test_always_on_interlocks_and_mixed_selection(self):
        plain = Gallery.objects.create(photographer=self.gallery.photographer, name="Plain", slug="plain")
        empty = Album.objects.create(gallery=plain, name="Other")
        with self.settings(GALLERY_ASSET_REMOVAL_ENABLED=False, GALLERY_DELETION_REQUESTS_ENABLED=False):
            for target in (self.photo, self.gallery.photos.all(), self.album,
                           Album.objects.filter(pk__in=[self.album.pk, empty.pk])):
                with self.assertRaises(ProtectedError), transaction.atomic():
                    target.delete()
        self.assertEqual(self.gallery.photos.count(), 2)
        self.assertTrue(plain.albums.exists())
        self.assertTrue(self.album.photos.exists())
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_previous_ownership_protected_without_current_owners(self):
        self.gallery.client_owners.all().delete()
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=1)
        with self.assertRaises(ProtectedError), transaction.atomic():
            self.photo.delete()
        self.assertEqual(self.client.post(self.start, self.payload).status_code, 404)

    def test_block_replacement_and_reparent_but_allow_organization(self):
        plain = Gallery.objects.create(photographer=self.gallery.photographer, name="Plain", slug="plain")
        self.photo.file = "replacement.jpg"
        with self.assertRaises(PermissionDenied):
            self.photo.save()
        with self.assertRaises(PermissionDenied):
            self.gallery.photos.update(file="replacement.jpg")
        with self.assertRaises(PermissionDenied):
            with transaction.atomic():
                GalleryPhoto.objects.bulk_update([self.photo], ["file"])
        with self.assertRaises(PermissionDenied):
            self.gallery.albums.update(gallery=plain)
        self.photo.refresh_from_db()
        self.assertEqual(self.photo.file.name, self.key)
        self.gallery.photos.update(is_visible=False)
        self.album.photos.remove(self.photo)
        self.assertFalse(self.album.photos.exists())
        self.assertEqual(self.gallery.photos.count(), 2)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_direct_file_operations_never_touch_storage(self):
        from django.core.files.base import ContentFile
        with patch.object(self.photo.file.storage, "delete") as delete, \
                patch.object(self.photo.file.storage, "save") as save:
            with self.assertRaises(PermissionDenied):
                self.photo.file.delete(save=False)
            with self.assertRaises(PermissionDenied):
                self.photo.file.save("overwrite.jpg", ContentFile(b"replacement"), save=False)
            delete.assert_not_called()
            save.assert_not_called()

    def test_legacy_bulk_delete_still_works_for_never_owned_gallery(self):
        from apps.galleries.deletion_guard import delete_studio_photos
        plain = Gallery.objects.create(photographer=self.gallery.photographer, name="Plain", slug="plain")
        photo = GalleryPhoto.objects.create(gallery=plain, photographer=plain.photographer,
            file=f"galleries/{plain.photographer_id}/{plain.pk}/originals/legacy.jpg",
            original_name="legacy.jpg", file_size=1, status=GalleryPhoto.Status.COMPLETED)
        delete_studio_photos(plain, [photo.pk])
        self.assertFalse(plain.photos.exists())
        with self.assertRaises(PermissionDenied):
            delete_studio_photos(self.gallery, [self.photo.pk])
        self.assertEqual(self.gallery.photos.count(), 2)

    def test_aborted_legacy_batch_does_not_partially_delete(self):
        from apps.galleries.deletion_guard import delete_studio_photos
        plain = Gallery.objects.create(photographer=self.gallery.photographer, name="Plain", slug="plain")
        photo = GalleryPhoto.objects.create(gallery=plain, photographer=plain.photographer,
            file=f"galleries/{plain.photographer_id}/{plain.pk}/originals/legacy.jpg",
            original_name="legacy.jpg", file_size=1, status=GalleryPhoto.Status.COMPLETED)
        with self.assertRaises(ProtectedError):
            delete_studio_photos(plain, [photo.pk, self.photo.pk])
        self.assertTrue(plain.photos.exists())
        self.assertEqual(self.gallery.photos.count(), 2)

    def test_selection_is_strict_private_and_never_falls_back_to_gallery(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        self.assertEqual(strict.post(self.start, self.payload).status_code, 403)
        self.assertEqual(self.client.get(self.start).status_code, 405)
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 404)
        self.assertEqual(self.client.post(self.start, self.data).status_code, 404)
        with self.settings(GALLERY_ASSET_REMOVAL_ENABLED=False):
            self.assertEqual(self.client.post(self.start, self.payload).status_code, 404)
        for ids in ([], [0], [-1], [2**63], [self.photo.pk]*2, list(range(1, 52)), ["01"]):
            self.assertEqual(self.client.post(self.start, self.payload | {"asset_id": ids}).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.start, self.payload).status_code, 404)
        self.assertFalse(GalleryDeletionRequest.objects.exists())

    def test_foreign_hidden_and_mixed_ids_rejected(self):
        other = Gallery.objects.create(photographer=self.gallery.photographer, name="Plain", slug="plain")
        album = Album.objects.create(gallery=other, name="Other")
        self.gallery.photos.filter(pk=self.keep.pk).update(is_visible=False)
        for kind, ids in (("photos", [self.keep.pk, self.photo.pk]), ("albums", [self.album.pk, album.pk])):
            response = self.client.post(self.start, self.payload | {"asset_kind": kind, "asset_id": ids})
            self.assertEqual(response.status_code, 404)
        self.assertFalse(GalleryDeletionRequest.objects.exists())

    def test_scope_is_immutable_and_idempotent(self):
        self.open_selection()
        self.assertEqual(self.client.post(self.start, self.payload).json()["request_id"], self.row.pk)
        self.assertEqual(self.client.post(self.start, self.payload | {"asset_id": [self.keep.pk]}).status_code, 404)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 404)
        self.assertEqual(self.client.post(self.url, self.data | {"submission_id": str(uuid4())}).status_code, 409)
        with self.assertRaises(ValueError):
            GalleryDeletionRequest.objects.filter(pk=self.row.pk).update(asset_scope=None)
        self.row.asset_scope = None
        with self.assertRaises(ValueError):
            self.row.save()
        self.row.refresh_from_db()
        self.assertNotIn("owned.jpg", str(self.row.asset_scope))
        self.assertNotIn(self.key, str(self.row.asset_scope))

    def test_token_and_all_owners_required(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        self.open_selection()
        bad = self.consent | {"decision": "approve", "asset_token": "wrong"}
        self.assertEqual(self.client.post(self.vote_url, bad).status_code, 404)
        vote = self.consent | {"decision": "approve"}
        self.assertEqual(self.client.post(self.vote_url, vote).json()["status"], "pending")
        self.client.force_login(self.studio)
        self.assertEqual(self.client.post(self.review_url, self.execute).status_code, 404)
        self.client.force_login(self.other)
        second = reverse("galleries:decide_gallery_deletion", args=[self.second.pk, self.row.pk])
        self.assertEqual(self.client.post(second, vote).json()["status"], "review")
        self.assertEqual(self.client.post(self.review_url, self.execute).status_code, 404)

    def test_stale_selection_cannot_execute(self):
        self.approve()
        self.gallery.photos.filter(pk=self.photo.pk).update(is_visible=False)
        self.assertEqual(self.client.post(self.review_url, self.execute).status_code, 404)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, "stale")
        self.assertEqual(self.gallery.photos.count(), 2)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_retention_flags_and_scope_rechecked(self):
        self.approve()
        for change in ({"asset_id": self.keep.pk}, {"asset_token": ""}, {"retention_confirmed": ""}, {"gallery_name": "wrong"}):
            self.assertEqual(self.client.post(self.review_url, self.execute | change).status_code, 404)
        with self.settings(GALLERY_ASSET_REMOVAL_ENABLED=False):
            self.assertEqual(self.client.post(self.review_url, self.execute).status_code, 404)
        Gallery.objects.filter(pk=self.gallery.pk).update(retention_until=timezone.localdate())
        self.assertEqual(self.client.post(self.review_url, self.execute).status_code, 409)
        self.assertEqual(self.gallery.photos.count(), 2)

    def test_selected_photo_removal_and_retry(self):
        self.approve()
        with patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async") as dispatch, \
                patch("apps.galleries.card_derivatives.queue_card_refresh") as refresh:
            with self.captureOnCommitCallbacks(execute=True):
                for _ in range(2):
                    self.assertEqual(self.client.post(self.review_url, self.execute).json()["status"], "executed")
                dispatch.assert_not_called()
            dispatch.assert_called_once_with(retry=False)
            refresh.assert_called_once_with(self.gallery.pk)
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (1, 20))
        self.assertEqual(self.gallery.photos.get().pk, self.keep.pk)
        self.assertFalse(self.album.photos.exists())
        self.assertEqual(self.row.events.filter(kind="executed").count(), 1)
        self.assertEqual(GalleryStorageDeletion.objects.count(), 4)
        self.assertFalse(GalleryStorageDeletion.objects.filter(object_key__contains="keep").exists())
        from apps.galleries.deletion_guard import delete_reviewed_gallery
        with self.assertRaises(PermissionDenied):
            delete_reviewed_gallery(self.gallery, self.row)

    def test_bulk_removes_exact_selection(self):
        self.payload["asset_id"] = [self.keep.pk, self.photo.pk]
        self.approve()
        self.assertEqual(self.client.post(self.review_url, self.execute).json()["status"], "executed")
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (0, 0))
        self.assertEqual(GalleryStorageDeletion.objects.count(), 8)
        self.assertTrue(self.gallery.albums.exists())

    def test_album_only_preserves_photos_and_counters(self):
        self.payload.update(asset_kind="albums", asset_id=[self.album.pk])
        self.approve()
        self.assertEqual(self.client.post(self.review_url, self.execute).json()["status"], "executed")
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (2, 30))
        self.assertFalse(self.gallery.albums.exists())
        self.assertEqual(self.gallery.photos.count(), 2)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_late_failure_rolls_back_selection_and_evidence(self):
        self.approve()
        with patch("apps.galleries.card_derivatives.queue_card_refresh", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.client.post(self.review_url, self.execute)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, "review")
        self.assertTrue(self.album.photos.exists())
        self.assertFalse(GalleryStorageDeletion.objects.exists())
        self.assertFalse(self.row.events.filter(kind="executed").exists())

    def test_cleanup_never_touches_live_original_or_variants(self):
        enqueue_storage_deletions([dict(storage_backend="b2", object_key=self.key,
            photographer_id=self.gallery.photographer_id, gallery_id=self.gallery.pk)])
        with patch("apps.galleries.storage_cleanup.delete_b2_object") as delete:
            self.assertEqual(process_storage_deletions(max_attempts=2)["failed"], 4)
            delete.assert_not_called()


@override_settings(**FLAGS)
@skipUnlessDBFeature("has_select_for_update")
class AssetRaceTests(AssetFixtures, TransactionTestCase):
    def compete(self, second):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections

        ready = Barrier(2, timeout=15)

        def post(spec):
            try:
                user, url, data = spec
                client = Client()
                client.force_login(user)
                ready.wait()
                return client.post(url, data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(post, spec) for spec in ((self.studio, self.review_url, self.execute), second)]
            return [job.result(timeout=30) for job in jobs]

    @patch("apps.galleries.card_derivatives.queue_card_refresh")
    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_execution_race_queues_exactly_once(self, dispatch, refresh):
        self.approve()
        self.assertEqual(self.compete((self.studio, self.review_url, self.execute)), [200, 200])
        dispatch.assert_called_once_with(retry=False)
        refresh.assert_called_once_with(self.gallery.pk)
        self.assertEqual(self.row.events.filter(kind="executed").count(), 1)
        self.assertEqual(GalleryStorageDeletion.objects.count(), 4)
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (1, 20))

    @patch("apps.galleries.card_derivatives.queue_card_refresh")
    @patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async")
    def test_execution_and_withdrawal_serialize(self, dispatch, refresh):
        self.approve()
        url = reverse("galleries:withdraw_deletion_consent", args=[self.invite.pk, self.row.pk])
        result = self.compete((self.owner, url, self.consent))
        self.assertCountEqual(result, [200, 404])
        executed = result[0] == 200
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, "executed" if executed else "revoked")
        self.assertEqual(dispatch.call_count, int(executed))
        self.assertEqual(refresh.call_count, int(executed))
        self.assertEqual(self.gallery.photos.count(), 1 if executed else 2)
        self.assertEqual(GalleryStorageDeletion.objects.count(), 4 if executed else 0)

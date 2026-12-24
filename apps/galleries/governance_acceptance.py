"""C.7 integrated qualification on an isolated local database. No provider access."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections, transaction
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from apps.accounts.erasure import assess_account_erasure
from apps.accounts.models import User
from apps.billing.models import Plan
from apps.internal_ops.iw13_governance import submit_privacy_request
from apps.internal_ops.iw13_models import PrivacyRequest
from apps.internal_ops.iw3_fixtures import assert_test_database
from apps.internal_ops.models import Department, SupportTicket
from .deletion_test_fixtures import DeletionFixtures
from .models import Gallery, GalleryDeletionRequest, GalleryOwnershipNomination, GalleryStorageDeletion
from .storage_cleanup import process_storage_deletions, requeue_generated_variants_for_deleted_gallery


FLAGS = dict(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True, GALLERY_DELETION_REQUESTS_ENABLED=True,
             GALLERY_DELETION_EXECUTION_ENABLED=True, GALLERY_ASSET_REMOVAL_ENABLED=True,
             GALLERY_STORAGE_BACKEND="b2", GALLERY_STORAGE_ENVIRONMENT="dev",
             GALLERY_STORAGE_DELETION_MAX_ATTEMPTS=3)


class IntegratedFixtures(DeletionFixtures):
    def setUp(self):
        assert_test_database()
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        super().setUp()
        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = timezone.localdate() - timedelta(days=1)
        self.gallery.image_count = 1
        self.gallery.storage_used = 10
        self.gallery.save(update_fields=["retention_type", "retention_until", "image_count", "storage_used"])
        with patch("apps.galleries.tasks.generate_gallery_photo_derivatives.delay"):
            self.key = self.add_original()
        self.photo = self.gallery.photos.get()
        self.ticket = SupportTicket.objects.create(requester=self.owner, category="account",
                                                   subject="Private intake", description="Private details")
        for target in ("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async",
                       "apps.galleries.card_derivatives.queue_card_refresh"):
            mock = patch(target)
            self.addCleanup(mock.stop)
            service = mock.start()
            if target.endswith("apply_async"):
                self.dispatch = service

    def approve(self, *, whole=False):
        if whole:
            row = self.submit()
            self.confirm = {"confirm": "yes", "ownership_revision": "0"}
        else:
            url = reverse("galleries:request_asset_removal", args=[self.invite.pk])
            receipt = self.client.post(url, self.data | {"asset_kind": "photos", "asset_id": [self.photo.pk]}).json()
            row = GalleryDeletionRequest.objects.get(pk=receipt["request_id"])
            self.confirm = {"confirm": "yes", "ownership_revision": "0", "asset_token": receipt["asset_token"]}
        self.row = row
        vote = reverse("galleries:decide_gallery_deletion", args=[self.invite.pk, row.pk])
        self.assertEqual(self.client.post(vote, self.confirm | {"decision": "approve"}).json()["status"], "review")
        self.review = reverse("galleries:review_gallery_deletion", args=[self.gallery.public_id, row.pk])
        self.execute = self.confirm | {"action": "execute", "retention_confirmed": "yes",
                                      "gallery_name": self.gallery.name}
        self.client.force_login(self.studio)

    def intake(self):
        return submit_privacy_request(self.owner, kind="account_erasure", ticket_id=self.ticket.pk)

    def retained(self):
        self.row.refresh_from_db()
        self.assertFalse(self.row.events.filter(kind="executed").exists())
        self.assertIsNone(self.row.cleared_retention_until)
        self.assertTrue(self.gallery.photos.filter(pk=self.photo.pk).exists())
        self.assertTrue(self.gallery.client_owners.filter(user=self.owner).exists())
        self.dispatch.assert_not_called()


@override_settings(**FLAGS)
class IntegratedGovernanceTests(IntegratedFixtures, TestCase):
    def test_referred_erasure_blocks_stale_execution_without_disclosure(self):
        self.approve()
        case = self.intake()
        self.assertEqual(self.intake(), case)
        self.assertTrue(PrivacyRequest.objects.filter(pk=case, subject=self.owner).exists())
        counts = assess_account_erasure(self.owner)
        self.assertEqual((counts.client_ownerships, counts.final_client_ownerships), (1, 1))
        self.assertTrue(all(type(value) is int for value in counts.as_counts().values()))
        with self.assertRaises(ProtectedError), transaction.atomic():
            User.objects.filter(pk=self.owner.pk).delete()
        result = self.client.post(self.review, self.execute)
        self.assertEqual(result.status_code, 409)
        self.assertEqual(set(result.json()), {"error"})
        self.assertNotIn(self.owner.email, result.json()["error"])
        self.assertNotIn(self.ticket.subject, result.json()["error"])
        self.retained()
        self.assertFalse(GalleryStorageDeletion.objects.exists())
        self.client.force_login(self.owner)
        revoke = reverse("galleries:withdraw_deletion_consent", args=[self.invite.pk, self.row.pk])
        self.assertEqual(self.client.post(revoke, self.confirm).json()["status"], "revoked")

    def test_studio_erasure_blocks_whole_gallery_and_keeps_decline(self):
        self.approve(whole=True)
        ticket = SupportTicket.objects.create(requester=self.studio, category="account",
                                               subject="Review", description="Studio")
        submit_privacy_request(self.studio, kind="account_erasure", ticket_id=ticket.pk)
        self.assertEqual(assess_account_erasure(self.studio).studio_galleries, 1)
        self.assertEqual(self.client.post(self.review, self.execute).status_code, 409)
        result = self.client.post(self.review, self.confirm | {"action": "decline"})
        self.assertEqual(result.json()["status"], "declined")
        self.retained()

    def test_foreign_case_does_not_block_and_guest_cannot_execute(self):
        self.approve()
        PrivacyRequest.objects.create(subject=self.other, kind="account_erasure")
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.review, self.execute).status_code, 404)
        self.retained()
        self.client.force_login(self.studio)
        self.assertEqual(self.client.post(self.review, self.execute).json()["status"], "executed")
        self.assertEqual(assess_account_erasure(self.owner).final_client_ownerships, 1)

    def test_new_owner_invalidates_selected_asset_consent(self):
        self.approve()
        GalleryOwnershipNomination.objects.create(gallery=self.gallery, user=self.other, nominated_by=self.studio)
        self.assertEqual(self.client.post(self.review, self.execute).status_code, 409)
        self.client.force_login(self.other)
        accept = reverse("galleries:respond_ownership", args=[self.second.pk])
        self.assertEqual(self.client.post(accept, {"action": "accept"}).status_code, 302)
        self.client.force_login(self.studio)
        self.assertEqual(self.client.post(self.review, self.execute).status_code, 404)
        self.retained()
        self.assertEqual(self.row.status, "stale")
        self.assertEqual(assess_account_erasure(self.owner).final_client_ownerships, 0)

    def test_stale_full_save_cannot_reverse_retention_extension_or_quota(self):
        self.approve()
        future = timezone.localdate() + timedelta(days=14)
        change = self.confirm | {"action": "set_retention", "retention_until": future.isoformat()}
        self.assertEqual(self.client.post(self.review, change).status_code, 200)
        self.gallery.name = "Renamed"
        self.gallery.storage_used = 0
        self.gallery.image_count = 0
        self.gallery.save()
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.retention_until, future)
        self.assertEqual((self.gallery.image_count, self.gallery.storage_used), (1, 10))
        self.assertEqual(self.client.post(self.review, self.execute | {"gallery_name": "Renamed"}).status_code, 409)
        self.retained()

    def test_exhausted_or_completed_key_cannot_authorize_unrecoverable_removal(self):
        self.approve()
        old = GalleryStorageDeletion.objects.create(storage_backend="b2", object_key="private/dev/" + self.key,
            gallery_id=self.gallery.pk, photographer_id=self.gallery.photographer_id, attempts=3)
        for completed in (None, timezone.now()):
            old.completed_at = completed
            old.save(update_fields=["completed_at"])
            self.assertEqual(self.client.post(self.review, self.execute).status_code, 409)
            self.assertEqual(GalleryStorageDeletion.objects.count(), 1)
            self.retained()

    def test_whole_gallery_cleanup_identity_conflict_rolls_back(self):
        self.approve(whole=True)
        GalleryStorageDeletion.objects.create(storage_backend="b2", object_key="private/dev/" + self.key,
            gallery_id=self.gallery.pk + 1, photographer_id=self.gallery.photographer_id)
        self.assertEqual(self.client.post(self.review, self.execute).status_code, 409)
        self.retained()
        self.assertEqual(GalleryStorageDeletion.objects.count(), 1)

    def test_publish_failure_retry_late_variants_and_idempotent_receipt(self):
        self.approve()
        self.dispatch.side_effect = RuntimeError("broker unavailable")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(self.review, self.execute).json()["status"], "executed")
        self.dispatch.assert_called_once_with(retry=False)
        self.assertEqual(GalleryStorageDeletion.objects.filter(completed_at=None).count(), 4)
        with patch("apps.galleries.storage_cleanup.delete_b2_object", side_effect=RuntimeError("storage")) as provider:
            self.assertEqual(process_storage_deletions()["failed"], 4)
            provider.side_effect = None
            self.assertEqual(process_storage_deletions()["completed"], 4)
            self.assertEqual(process_storage_deletions()["completed"], 0)
            requeue_generated_variants_for_deleted_gallery(photo=self.photo)
            self.assertEqual(process_storage_deletions()["completed"], 3)
            self.assertEqual(provider.call_count, 11)
        self.assertEqual(self.client.post(self.review, self.execute).json()["status"], "executed")
        self.assertEqual(self.row.events.filter(kind="executed").count(), 1)
        self.assertEqual(GalleryStorageDeletion.objects.filter(completed_at=None).count(), 0)

    @patch("apps.galleries.management.commands.check_gallery_governance.MigrationRecorder.applied_migrations",
           return_value={("galleries", "0055_asset_scope"): True})
    def test_preflight_is_aggregate_only_and_detects_exhaustion(self, migrations):
        self.approve()
        GalleryStorageDeletion.objects.create(storage_backend="b2", object_key="private/dev/" + self.key,
            gallery_id=self.gallery.pk, photographer_id=self.gallery.photographer_id, attempts=3)
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command("check_gallery_governance", strict=True, stdout=output)
        data = json.loads(output.getvalue())
        self.assertIn("exhausted_cleanup", data["blockers"])
        self.assertEqual(data["counts"]["open_asset_requests"], 1)
        for private in (self.key, self.owner.email, str(self.owner.pk)):
            self.assertNotIn(private, output.getvalue())
        self.assertEqual(GalleryStorageDeletion.objects.get().attempts, 3)
        self.retained()

    @override_settings(GALLERY_DELETION_REQUESTS_ENABLED=False)
    @patch("apps.galleries.management.commands.check_gallery_governance.MigrationRecorder.applied_migrations",
           return_value={})
    def test_missing_migration_and_inconsistent_flags_fail_preflight(self, migrations):
        out = StringIO()
        call_command("check_gallery_governance", stdout=out)
        data = json.loads(out.getvalue())
        self.assertEqual(data["counts"], {})
        self.assertIn("inconsistent_flags", data["blockers"])
        self.assertIn("asset_scope_migration_missing", data["blockers"])


@override_settings(**FLAGS)
@skipUnlessDBFeature("has_select_for_update")
class IntegratedRaceTests(IntegratedFixtures, TransactionTestCase):
    def race(self, other):
        barrier = Barrier(2, timeout=15)

        def run(fn):
            try:
                barrier.wait()
                return fn()
            finally:
                connections.close_all()

        def execute():
            client = Client()
            client.force_login(self.studio)
            return client.post(self.review, self.execute).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(run, fn) for fn in (execute, other)]
            return [job.result(timeout=30) for job in jobs]

    def test_account_erasure_and_asset_execution_serialize(self):
        self.approve()
        result, case = self.race(self.intake)
        self.assertTrue(PrivacyRequest.objects.filter(subject=self.owner, pk=case).exists())
        self.assertIn(result, (200, 409))
        self.row.refresh_from_db()
        self.assertTrue(self.gallery.client_owners.filter(user=self.owner).exists())
        if result == 409:
            self.retained()
            self.assertFalse(GalleryStorageDeletion.objects.exists())
        else:
            self.assertEqual(self.row.status, "executed")
            self.assertFalse(self.gallery.photos.exists())
            self.assertEqual(GalleryStorageDeletion.objects.count(), 4)
            self.dispatch.assert_called_once_with(retry=False)

    def test_asset_execution_and_nomination_acceptance_serialize(self):
        self.approve()
        GalleryOwnershipNomination.objects.create(gallery=self.gallery, user=self.other, nominated_by=self.studio)

        def accept():
            client = Client()
            client.force_login(self.other)
            return client.post(reverse("galleries:respond_ownership", args=[self.second.pk]),
                               {"action": "accept"}).status_code

        result, accepted = self.race(accept)
        self.assertIn(result, (404, 409))
        self.assertEqual(accepted, 302)
        self.retained()
        self.assertEqual(self.row.status, "stale")
        self.assertEqual(self.gallery.client_owners.count(), 2)

    def test_asset_execution_and_retention_extension_serialize(self):
        self.approve()
        future = timezone.localdate() + timedelta(days=7)

        def extend():
            client = Client()
            client.force_login(self.studio)
            return client.post(self.review, self.confirm | {
                "action": "set_retention", "retention_until": future.isoformat()}).status_code

        results = self.race(extend)
        self.assertIn(results, ([200, 404], [409, 200]))
        self.gallery.refresh_from_db()
        if results[0] == 409:
            self.retained()
            self.assertEqual(self.gallery.retention_until, future)
        else:
            self.assertEqual(self.gallery.image_count, 0)
            self.assertEqual(GalleryStorageDeletion.objects.count(), 4)
            self.dispatch.assert_called_once_with(retry=False)

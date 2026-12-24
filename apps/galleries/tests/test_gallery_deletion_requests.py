from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse

from apps.accounts.models import PhotographerProfile, User
from apps.galleries.deletion_test_fixtures import DeletionFixtures
from apps.galleries.models import (
    Gallery, GalleryActivity, GalleryClientOwner, GalleryDeletionEvent, GalleryDeletionRequest,
    GalleryInvitation, GalleryOwnershipNomination, GalleryStorageDeletion,
)


@override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True, GALLERY_DELETION_REQUESTS_ENABLED=True)
class GalleryDeletionRequestTests(DeletionFixtures, TestCase):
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

    def test_shared_gallery_direct_and_bulk_deletion_denied_even_with_flags_off(self):
        from django.db.models.deletion import ProtectedError
        with self.settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=False, GALLERY_DELETION_REQUESTS_ENABLED=False):
            with self.assertRaises(ProtectedError), transaction.atomic():
                self.gallery.delete()
            with self.assertRaises(ProtectedError), transaction.atomic():
                Gallery.objects.filter(pk=self.gallery.pk).delete()
        self.assertTrue(self.gallery.client_owners.filter(user=self.owner).exists())

    def prepare_review(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.internal_ops.models import Department
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = timezone.localdate() - timedelta(days=1)
        self.gallery.save(update_fields=["retention_type", "retention_until"])
        row = self.submit()
        self.assertEqual(self.vote(row).json()["status"], "review")
        self.client.force_login(self.studio)
        self.review_url = reverse("galleries:review_gallery_deletion", args=[self.gallery.public_id, row.pk])
        self.review_data = {"action": "execute", "ownership_revision": "0", "gallery_name": self.gallery.name,
                            "confirm": "yes", "retention_confirmed": "yes"}
        return row

    def review(self, **changes):
        return self.client.post(self.review_url, self.review_data | changes)

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_evidence_survives_gallery_cascade(self):
        row = self.prepare_review()
        public_id = self.gallery.public_id
        with patch("apps.galleries.deletion_review.enqueue_gallery_storage_cleanup") as cleanup:
            for _ in range(2):
                self.assertEqual(self.review().json()["status"], "executed")
            cleanup.assert_called_once()
        self.assertFalse(Gallery.objects.filter(pk=self.gallery.pk).exists())
        row.refresh_from_db()
        self.assertIsNone(row.gallery_id)
        self.assertEqual(row.gallery_public_id, public_id)
        self.assertEqual(row.events.get(kind="opened").actor_id, self.owner.pk)
        self.assertEqual(row.events.get(kind="executed").actor_id, self.studio.pk)
        self.assertEqual(row.decisions.get().owner_id, self.owner.pk)

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=False)
    def test_execution_flag_and_independent_decline(self):
        row = self.prepare_review()
        self.assertEqual(self.review().status_code, 404)
        for _ in range(2):
            self.assertEqual(self.review(action="decline").json()["status"], "declined")
        self.assertEqual(row.events.get(kind="declined").actor_id, self.studio.pk)
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_only_independent_studio_can_execute(self):
        row = self.prepare_review()
        self.client.force_login(self.owner)
        self.assertEqual(self.review().status_code, 404)
        PhotographerProfile.objects.create(user=self.other, slug="foreign-review")
        self.client.force_login(self.other)
        self.assertEqual(self.review().status_code, 404)
        self.client.force_login(self.studio)
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.studio)
        self.assertEqual(self.review().status_code, 404)
        row.refresh_from_db()
        self.assertEqual(row.status, "review")

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_confirmation_revision_csrf_and_post(self):
        self.prepare_review()
        self.assertEqual(self.client.get(self.review_url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.studio)
        self.assertEqual(strict.post(self.review_url, self.review_data).status_code, 403)
        for field in ("confirm", "retention_confirmed", "gallery_name", "ownership_revision", "action"):
            self.assertEqual(self.review(**{field: "wrong"}).status_code, 404)

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_retention_and_scheduling_fail_closed(self):
        from django.utils import timezone
        self.prepare_review()
        for changes in ({"retention_until": timezone.localdate()}, {"retention_until": None},
                        {"scheduled_deletion_at": timezone.now()}, {"retention_type": "indefinite"}):
            with transaction.atomic():
                Gallery.objects.filter(pk=self.gallery.pk).update(**changes)
                self.assertEqual(self.review().status_code, 409)
                transaction.set_rollback(True)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_order_preserved_and_no_soft_delete(self):
        from apps.galleries.models import GalleryStore, GalleryOrder
        self.prepare_review()
        store, _ = GalleryStore.objects.get_or_create(gallery=self.gallery, photographer=self.gallery.photographer)
        order = GalleryOrder.objects.create(gallery=self.gallery, store=store, photographer=self.gallery.photographer,
            order_number="review-test", customer_name="Client", customer_email=self.owner.email)
        self.assertEqual(self.review().status_code, 409)
        self.gallery.refresh_from_db()
        self.assertIsNone(self.gallery.deleted_at)
        self.assertTrue(GalleryOrder.objects.filter(pk=order.pk).exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_iw13_hold_and_open_privacy_request_block_execution(self):
        from apps.internal_ops.iw13_models import ComplianceObligation, PrivacyRequest
        self.prepare_review()
        hold = ComplianceObligation.objects.create(kind="retention", hold_active=True)
        self.assertEqual(self.review().status_code, 409)
        ComplianceObligation.objects.filter(pk=hold.pk).update(hold_active=False)
        PrivacyRequest.objects.create(kind="restriction", subject=self.owner)
        self.assertEqual(self.review().status_code, 409)

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_fresh_eligibility_and_consent_required(self):
        row = self.prepare_review()
        User.objects.filter(pk=self.owner.pk).update(email_verified=False)
        self.assertEqual(self.review().status_code, 409)
        User.objects.filter(pk=self.owner.pk).update(email_verified=True)
        row.decisions.all().delete()
        self.assertEqual(self.review().status_code, 409)
        self.assertFalse(row.events.filter(kind="executed").exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_cleanup_failure_rolls_back_execution(self):
        row = self.prepare_review()
        with patch("apps.galleries.deletion_review.enqueue_gallery_storage_cleanup", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.review()
        row.refresh_from_db()
        self.assertEqual(row.status, "review")
        self.assertFalse(row.events.filter(kind="executed").exists())
        self.assertTrue(self.gallery.client_owners.exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_photographer_sets_date_without_backdating_or_shortening(self):
        from datetime import timedelta
        from django.utils import timezone
        row = self.prepare_review()
        Gallery.objects.filter(pk=self.gallery.pk).update(retention_type="indefinite", retention_until=None)
        today = timezone.localdate()
        def set_date(offset):
            return self.review(action="set_retention", retention_until=(today + timedelta(days=offset)).isoformat())
        self.assertEqual(set_date(-1).status_code, 409)
        self.assertEqual(set_date(2).json()["status"], "review")
        self.assertEqual(set_date(1).status_code, 409)
        self.assertEqual(self.review().status_code, 409)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.retention_until, today + timedelta(days=2))
        self.assertFalse(row.events.filter(kind="executed").exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True, GALLERY_STORAGE_BACKEND="b2",
                       GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_execution_queues_original_and_variants_once(self):
        row = self.prepare_review()
        key = self.add_original()
        with patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async") as dispatch:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.review().json()["status"], "executed")
                self.assertEqual(self.review().json()["status"], "executed")
                dispatch.assert_not_called()
            dispatch.assert_called_once_with(retry=False)
        ledger = GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk,
            photographer_id=self.gallery.photographer_id, completed_at=None)
        self.assertEqual(ledger.count(), 4)
        self.assertTrue(ledger.filter(object_key="private/dev/" + key).exists())
        row.refresh_from_db()
        self.assertEqual(row.cleared_retention_until, self.gallery.retention_until)

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_pending_upload_blocks_execution(self):
        from apps.galleries.models import GalleryPhoto
        self.prepare_review()
        GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.gallery.photographer,
            file="pending.jpg", original_name="pending.jpg", file_size=10, status="uploading")
        self.assertEqual(self.review().status_code, 409)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_withdrawn_consent_prevents_execution(self):
        row = self.prepare_review()
        self.client.force_login(self.owner)
        self.assertEqual(self.revoke(row).json()["status"], "revoked")
        self.client.force_login(self.studio)
        self.assertEqual(self.review().status_code, 404)
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())

    def vote(self, row, choice="approve", invitation=None, **changes):
        url = reverse("galleries:decide_gallery_deletion", args=[(invitation or self.invite).pk, row.pk])
        data = {"decision": choice, "confirm": "yes", "ownership_revision": "0"}
        return self.client.post(url, data | changes)

    def shared_request(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        return self.submit()

    def test_every_owner_including_requester_must_approve(self):
        row = self.shared_request()
        self.assertFalse(row.decisions.exists())
        self.client.force_login(self.other)
        self.assertEqual(self.vote(row, invitation=self.second).json()["status"], "pending")
        self.client.force_login(self.owner)
        self.assertEqual(self.vote(row).json(), {"request_id": row.pk, "status": "review"})
        self.assertEqual(row.decisions.count(), 2)
        self.assertEqual(row.events.filter(kind="review").count(), 1)
        self.gallery.refresh_from_db()
        self.assertIsNone(self.gallery.deleted_at)
        self.assertIsNone(self.gallery.scheduled_deletion_at)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_single_owner_requires_explicit_consent_and_review_remains_open(self):
        row = self.submit()
        self.assertEqual(self.vote(row).json()["status"], "review")
        self.assertEqual(self.vote(row).json()["status"], "review")
        self.assertEqual(row.decisions.count(), 1)
        self.assertEqual(row.events.filter(kind="review").count(), 1)
        self.data["submission_id"] = str(uuid4())
        self.assertEqual(self.client.post(self.url, self.data).status_code, 409)
        url = reverse("galleries:withdraw_gallery_deletion", args=[self.invite.pk, row.pk])
        self.assertEqual(self.client.post(url, {"confirm": "yes"}).json()["status"], "withdrawn")
        self.assertEqual(self.vote(row).status_code, 404)

    def test_rejection_closes_and_new_request_inherits_no_votes(self):
        row = self.shared_request()
        for _ in range(2):
            self.assertEqual(self.vote(row, "reject").json()["status"], "rejected")
        self.assertEqual(row.events.filter(kind="rejected", actor_id=self.owner.pk).count(), 1)
        self.assertEqual(row.decisions.count(), 1)
        self.client.force_login(self.other)
        self.assertEqual(self.vote(row, invitation=self.second).status_code, 404)
        self.client.force_login(self.owner)
        self.data["submission_id"] = str(uuid4())
        self.assertFalse(self.submit().decisions.exists())

    def test_repeated_and_conflicting_votes_do_not_change_consent(self):
        row = self.shared_request()
        for _ in range(2):
            self.assertEqual(self.vote(row).json()["status"], "pending")
        self.assertEqual(self.vote(row, "reject").status_code, 409)
        self.assertEqual(row.decisions.get().choice, "approve")
        self.assertEqual(GalleryActivity.objects.filter(gallery=self.gallery,
            title="Gallery deletion approval recorded").count(), 1)

    def test_decision_requires_post_csrf_flags_and_confirmation(self):
        row = self.submit()
        url = reverse("galleries:decide_gallery_deletion", args=[self.invite.pk, row.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        self.assertEqual(strict.post(url, self.data | {"decision": "approve"}).status_code, 403)
        for flag in ("GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", "GALLERY_DELETION_REQUESTS_ENABLED"):
            with self.settings(**{flag: False}):
                self.assertEqual(self.vote(row).status_code, 404)
        for change in ({"decision": ["approve", "reject"]}, {"decision": "yes"}, {"confirm": ""},
                       {"ownership_revision": "1"}):
            self.assertEqual(self.vote(row, **change).status_code, 404)
        self.assertFalse(row.decisions.exists())

    def test_guest_and_foreign_invitation_cannot_vote(self):
        row = self.submit()
        self.assertEqual(self.vote(row, invitation=self.second).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.vote(row, invitation=self.second, owner_id=str(self.owner.pk)).status_code, 404)
        self.assertFalse(row.decisions.exists())

    def test_revision_and_snapshot_must_both_match(self):
        row = self.submit()
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=1)
        self.assertEqual(self.vote(row, ownership_revision="1").status_code, 404)
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=0)
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        self.assertEqual(self.vote(row).status_code, 404)
        self.assertFalse(row.decisions.exists())

    def test_previous_voter_losing_access_blocks_review(self):
        row = self.shared_request()
        self.assertEqual(self.vote(row).status_code, 200)
        GalleryInvitation.objects.filter(pk=self.invite.pk).update(status=GalleryInvitation.Status.DISABLED)
        self.client.force_login(self.other)
        self.assertEqual(self.vote(row, invitation=self.second).status_code, 409)
        row.refresh_from_db()
        self.assertEqual(row.status, "pending")
        self.assertEqual(row.decisions.count(), 1)
        self.assertEqual(self.vote(row, "reject", self.second).json()["status"], "rejected")

    def test_review_invalidated_on_owner_acquisition(self):
        row = self.submit()
        self.assertEqual(self.vote(row).json()["status"], "review")
        GalleryOwnershipNomination.objects.create(gallery=self.gallery, user=self.other, nominated_by=self.studio)
        self.client.force_login(self.other)
        response = self.client.post(reverse("galleries:respond_ownership", args=[self.second.pk]), {"action": "accept"})
        self.assertEqual(response.status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.status, "stale")
        self.assertEqual(row.decisions.count(), 1)

    def test_database_rejects_duplicate_and_invalid_decisions(self):
        row = self.submit()
        with self.assertRaises(IntegrityError), transaction.atomic():
            row.decisions.create(owner_id=self.owner.pk, choice="invalid")
        self.assertEqual(self.vote(row).status_code, 200)
        with self.assertRaises(IntegrityError), transaction.atomic():
            row.decisions.create(owner_id=self.owner.pk, choice="reject")

    def test_review_audit_failure_rolls_back_final_vote(self):
        row = self.submit()
        with patch("apps.galleries.deletion_requests._record", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.vote(row)
        row.refresh_from_db()
        self.assertEqual(row.status, "pending")
        self.assertFalse(row.decisions.exists())
        self.assertFalse(GalleryActivity.objects.filter(gallery=self.gallery,
            title="Gallery deletion approval recorded").exists())

    def revoke(self, row, invitation=None, **changes):
        url = reverse("galleries:withdraw_deletion_consent", args=[(invitation or self.invite).pk, row.pk])
        return self.client.post(url, {"confirm": "yes", "ownership_revision": "0"} | changes)

    def test_coowner_revokes_pending_consent_once_without_erasing_evidence(self):
        row = self.shared_request()
        self.client.force_login(self.other)
        self.assertEqual(self.vote(row, invitation=self.second).json()["status"], "pending")
        for _ in range(2):
            self.assertEqual(self.revoke(row, self.second).json()["status"], "revoked")
        row.refresh_from_db()
        self.assertIsNotNone(row.closed_at)
        self.assertEqual(row.events.get(kind="revoked").actor_id, self.other.pk)
        self.assertEqual(row.decisions.get().choice, "approve")
        self.client.force_login(self.owner)
        self.assertEqual(self.vote(row).status_code, 404)
        self.assertEqual(self.submit().status, "revoked")
        self.data["submission_id"] = str(uuid4())
        fresh = self.submit()
        self.assertFalse(fresh.decisions.exists())
        self.assertEqual(self.revoke(row).status_code, 404)
        fresh.refresh_from_db()
        self.assertEqual(fresh.status, "pending")

    def test_coowner_can_end_review_without_impersonating_requester(self):
        row = self.shared_request()
        self.vote(row)
        self.client.force_login(self.other)
        self.assertEqual(self.vote(row, invitation=self.second).json()["status"], "review")
        self.assertEqual(self.revoke(row, self.second).json()["status"], "revoked")
        self.client.force_login(self.owner)
        self.assertEqual(self.revoke(row).status_code, 404)
        self.assertEqual(row.decisions.count(), 2)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_nonvoter_and_rejected_proposal_cannot_revoke(self):
        row = self.shared_request()
        self.vote(row)
        self.client.force_login(self.other)
        self.assertEqual(self.revoke(row, self.second).status_code, 404)
        self.assertEqual(self.vote(row, "reject", self.second).json()["status"], "rejected")
        self.client.force_login(self.owner)
        self.assertEqual(self.revoke(row).status_code, 404)
        self.assertFalse(row.events.filter(kind="revoked").exists())

    def test_consent_withdrawal_authentication_confirmation_and_revision(self):
        row = self.submit()
        self.vote(row)
        url = reverse("galleries:withdraw_deletion_consent", args=[self.invite.pk, row.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        self.assertEqual(strict.post(url, self.data).status_code, 403)
        for change in ({"confirm": ""}, {"ownership_revision": "1"}, {"ownership_revision": ["0", "0"]}):
            self.assertEqual(self.revoke(row, **change).status_code, 404)
        self.assertEqual(self.revoke(row, self.second).status_code, 404)
        with self.settings(GALLERY_DELETION_REQUESTS_ENABLED=False):
            self.assertEqual(self.revoke(row).status_code, 404)
        self.client.logout()
        self.assertEqual(self.revoke(row).status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.status, "review")

    def test_stale_edit_cannot_restore_old_revision(self):
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=2)
        self.gallery.name = "Updated"
        self.gallery.save()
        self.gallery.refresh_from_db()
        self.assertEqual((self.gallery.name, self.gallery.ownership_revision), ("Updated", 2))
        with self.assertRaises(ValueError):
            self.gallery.save(update_fields=["ownership_revision"])

    def test_revision_drift_closes_review_and_allows_fresh_intake(self):
        row = self.submit()
        self.vote(row)
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=1)
        self.assertEqual(self.revoke(row).status_code, 404)
        row.refresh_from_db()
        self.assertEqual(row.status, "stale")
        self.assertEqual(row.events.filter(kind="stale").count(), 1)
        self.data.update(submission_id=str(uuid4()), ownership_revision="1")
        self.assertFalse(self.submit().decisions.exists())

    def test_unversioned_membership_change_closes_old_request(self):
        row = self.submit()
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        self.assertEqual(self.vote(row).status_code, 404)
        row.refresh_from_db()
        self.assertEqual(row.status, "stale")
        self.assertFalse(row.decisions.exists())

    def test_revocation_audit_failure_preserves_review(self):
        row = self.submit()
        self.vote(row)
        with patch("apps.galleries.deletion_requests.log_gallery_activity", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.revoke(row)
        row.refresh_from_db()
        self.assertEqual(row.status, "review")
        self.assertIsNone(row.closed_at)
        self.assertFalse(row.events.filter(kind="revoked").exists())

    def owner_page(self, invitation=None):
        return self.client.get(reverse("galleries:ownership_review", args=[(invitation or self.invite).pk]))

    def studio_page(self):
        return self.client.get(reverse("galleries:ownership_roster", args=[self.gallery.pk]))

    def test_owner_ui_is_private_guest_and_flags_hide_panel(self):
        page = self.owner_page()
        self.assertContains(page, "Request gallery deletion")
        self.assertIn("no-store", page["Cache-Control"])
        for flag in ("GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", "GALLERY_DELETION_REQUESTS_ENABLED"):
            with self.settings(**{flag: False}):
                self.assertNotContains(self.owner_page(), 'id="gallery-deletion"')
        self.client.force_login(self.other)
        self.assertNotContains(self.owner_page(self.second), 'id="gallery-deletion"')
        self.assertEqual(self.studio_page().status_code, 404)

    def test_browser_submission_and_vote_return_to_client_panel(self):
        panel = self.owner_page().context["deletion"]
        response = self.client.post(self.url, self.data | {"submission_id": panel["submission_id"],
                                                          "presentation": "ownership"}, follow=True)
        self.assertContains(response, "Approve deletion")
        self.assertContains(response, "Withdraw my request")
        self.assertContains(response, "0 of 1")
        row = self.gallery.deletion_requests.get()
        url = reverse("galleries:decide_gallery_deletion", args=[self.invite.pk, row.pk])
        page = self.client.post(url, self.data | {"decision": "approve", "presentation": "ownership"}, follow=True)
        self.assertContains(page, "Withdraw my approval")
        self.assertContains(page, "Photographer review")
        self.assertNotContains(page, "Delete gallery permanently")

    def test_aggregate_only_and_no_other_owner_decision_details(self):
        row = self.shared_request()
        self.vote(row)
        self.client.force_login(self.other)
        page = self.owner_page(self.second)
        self.assertContains(page, "1 of 2")
        self.assertNotContains(page, self.owner.email)
        self.assertNotContains(page, str(self.owner.pk))
        self.assertNotContains(page, "Withdraw my approval")
        self.assertNotContains(page, "Withdraw my request")

    def test_studio_controls_wait_for_review_and_clearance(self):
        row = self.submit()
        self.client.force_login(self.studio)
        self.assertContains(self.studio_page(), "Awaiting votes")
        self.assertNotContains(self.studio_page(), "Decline request")
        self.client.force_login(self.owner)
        self.vote(row)
        self.client.force_login(self.studio)
        with self.settings(GALLERY_DELETION_EXECUTION_ENABLED=True):
            page = self.studio_page()
            self.assertContains(page, "Set retention date")
            self.assertContains(page, "Decline request")
            self.assertNotContains(page, 'name="gallery_name"')

    def test_execution_flag_hidden_and_order_blocked_in_review_ui(self):
        from apps.galleries.models import GalleryStore, GalleryOrder
        self.prepare_review()
        with self.settings(GALLERY_DELETION_EXECUTION_ENABLED=False):
            self.assertNotContains(self.studio_page(), 'name="gallery_name"')
        with self.settings(GALLERY_DELETION_EXECUTION_ENABLED=True):
            self.assertContains(self.studio_page(), 'name="gallery_name"')
            store, _ = GalleryStore.objects.get_or_create(gallery=self.gallery, photographer=self.gallery.photographer)
            GalleryOrder.objects.create(gallery=self.gallery, store=store, photographer=self.gallery.photographer,
                order_number="ui-hold", customer_name="Client", customer_email=self.owner.email)
            page = self.studio_page()
            self.assertContains(page, "Order history must be preserved")
            self.assertNotContains(page, 'name="gallery_name"')

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_browser_execution_receipt_authorized_reviewer_only(self):
        row = self.prepare_review()
        with patch("apps.galleries.deletion_review.enqueue_gallery_storage_cleanup"):
            response = self.review(presentation="ownership")
        url = reverse("galleries:deletion_receipt", args=[row.pk])
        self.assertRedirects(response, reverse("photographer_workspace:all_galleries"),
                             fetch_redirect_response=False)
        from django.contrib.messages import get_messages
        self.assertIn("Gallery deleted. Media cleanup is queued.",
                      [str(message) for message in get_messages(response.wsgi_request)])
        receipt = self.client.get(url)
        self.assertContains(receipt, "media cleanup is queued")
        self.assertIn("no-store", receipt["Cache-Control"])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_browser_conflict_returns_safe_feedback(self):
        self.submit()
        page = self.client.post(self.url, self.data | {"submission_id": str(uuid4()),
                                                       "presentation": "ownership"}, follow=True)
        self.assertContains(page, "A request is already pending.")
        self.assertEqual(self.gallery.deletion_requests.count(), 1)

    def test_browser_stale_vote_denied_without_leaking_roster(self):
        row = self.shared_request()
        response = self.vote(row, presentation="ownership", ownership_revision="99")
        self.assertContains(response, "Request unavailable", status_code=404)
        self.assertNotContains(response, self.other.email, status_code=404)
        self.assertFalse(row.decisions.exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_receipt_requires_continuing_verified_access(self):
        row = self.prepare_review()
        with patch("apps.galleries.deletion_review.enqueue_gallery_storage_cleanup"):
            self.assertEqual(self.review().json()["status"], "executed")
        url = reverse("galleries:deletion_receipt", args=[row.pk])
        User.objects.filter(pk=self.studio.pk).update(email_verified=False)
        self.assertEqual(self.client.get(url).status_code, 404)

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_open_browser_form_cannot_override_disabled_gates(self):
        row = self.prepare_review()
        self.assertContains(self.studio_page(), "Delete gallery permanently")
        for gate in ("GALLERY_DELETION_EXECUTION_ENABLED", "GALLERY_DELETION_REQUESTS_ENABLED",
                     "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED"):
            with self.subTest(gate=gate), self.settings(**{gate: False}):
                self.assertNotContains(self.studio_page(), "Delete gallery permanently")
                self.assertEqual(self.review(presentation="ownership").status_code, 404)
        row.refresh_from_db()
        self.assertEqual(row.status, "review")
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_ambiguous_execution_fields_fail_closed(self):
        row = self.prepare_review()
        for field, value in self.review_data.items():
            with self.subTest(field=field):
                self.assertEqual(self.review(**{field: [value, value]}).status_code, 404)
        row.refresh_from_db()
        self.assertEqual(row.status, "review")
        self.assertIsNone(row.closed_at)
        self.assertFalse(row.events.filter(kind="executed").exists())

    def test_mixed_bulk_delete_preserves_never_owned_and_formerly_owned(self):
        from django.db.models.deletion import ProtectedError
        plain = Gallery.objects.create(photographer=self.gallery.photographer, name="Plain", slug="plain")
        self.gallery.client_owners.all().delete()
        Gallery.objects.filter(pk=self.gallery.pk).update(ownership_revision=1)
        batch = Gallery.objects.filter(pk__in=[plain.pk, self.gallery.pk])
        with self.assertRaises(ProtectedError), transaction.atomic():
            batch.delete()
        self.assertEqual(batch.count(), 2)
        plain.delete()
        self.assertTrue(Gallery.objects.filter(pk=self.gallery.pk).exists())

    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True, GALLERY_STORAGE_BACKEND="b2",
                       GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_late_protection_rolls_back_ledger_audit_and_dispatch(self):
        from django.db.models.deletion import ProtectedError
        row = self.prepare_review()
        self.add_original()

        def block_delete(*args):
            self.assertEqual(GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk).count(), 4)
            raise ProtectedError("Protected dependency", [self.gallery])

        with patch("apps.galleries.deletion_guard.delete_reviewed_gallery", side_effect=block_delete), \
                patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async") as dispatch:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.review().status_code, 409)
            dispatch.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, "review")
        self.assertIsNone(row.cleared_retention_until)
        self.assertFalse(row.events.filter(kind="executed").exists())
        self.assertFalse(GalleryStorageDeletion.objects.exists())
        self.assertTrue(self.gallery.photos.exists())


@override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True, GALLERY_DELETION_REQUESTS_ENABLED=True)
class GalleryDeletionConcurrencyTests(DeletionFixtures, TransactionTestCase):
    def setUp(self):
        from apps.billing.models import Plan

        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        super().setUp()

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_approvals_enter_review_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections

        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        row = self.submit()
        barrier = Barrier(2, timeout=15)

        def approve(user_id, invitation_id):
            close_old_connections()
            try:
                client = Client()
                client.force_login(User.objects.get(pk=user_id))
                url = reverse("galleries:decide_gallery_deletion", args=[invitation_id, row.pk])
                barrier.wait()
                return client.post(url, {"confirm": "yes", "decision": "approve", "ownership_revision": "0"}).json()["status"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(approve, self.owner.pk, self.invite.pk)
            second = pool.submit(approve, self.other.pk, self.second.pk)
            self.assertCountEqual([first.result(timeout=30), second.result(timeout=30)], ["pending", "review"])
        row.refresh_from_db()
        self.assertEqual(row.status, "review")
        self.assertEqual(row.decisions.count(), 2)
        self.assertEqual(row.events.filter(kind="review").count(), 1)

    def compete(self, first, second):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections

        barrier = Barrier(2, timeout=15)

        def post(spec):
            user, url, data = spec
            close_old_connections()
            try:
                client = Client()
                client.force_login(User.objects.get(pk=user.pk))
                barrier.wait()
                return client.post(url, data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(post, spec) for spec in (first, second)]
            return [job.result(timeout=30) for job in jobs]

    @skipUnlessDBFeature("has_select_for_update")
    def test_revoke_and_last_approval_always_end_revoked(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        row = self.submit()
        ballot = {"decision": "approve", "confirm": "yes", "ownership_revision": "0"}
        vote = "galleries:decide_gallery_deletion"
        self.assertEqual(self.client.post(reverse(vote, args=[self.invite.pk, row.pk]), ballot).status_code, 200)
        revoke = reverse("galleries:withdraw_deletion_consent", args=[self.invite.pk, row.pk])
        result = self.compete((self.owner, revoke, {"confirm": "yes", "ownership_revision": "0"}),
                              (self.other, reverse(vote, args=[self.second.pk, row.pk]), ballot))
        self.assertEqual(result[0], 200)
        self.assertIn(result[1], (200, 404))
        row.refresh_from_db()
        self.assertEqual(row.status, "revoked")
        self.assertEqual(row.events.filter(kind="revoked").count(), 1)
        self.assertEqual(row.decisions.count(), 2 if result[1] == 200 else 1)
        self.assertFalse(GalleryStorageDeletion.objects.exists())

    @skipUnlessDBFeature("has_select_for_update")
    def test_approval_and_nomination_acceptance_always_end_stale(self):
        row = self.submit()
        GalleryOwnershipNomination.objects.create(gallery=self.gallery, user=self.other, nominated_by=self.studio)
        vote = reverse("galleries:decide_gallery_deletion", args=[self.invite.pk, row.pk])
        accept = reverse("galleries:respond_ownership", args=[self.second.pk])
        result = self.compete((self.owner, vote, {"decision": "approve", "confirm": "yes", "ownership_revision": "0"}),
                              (self.other, accept, {"action": "accept"}))
        self.assertEqual(result[1], 302)
        self.assertIn(result[0], (200, 404))
        self.gallery.refresh_from_db()
        row.refresh_from_db()
        self.assertEqual(self.gallery.ownership_revision, 1)
        self.assertEqual(row.status, "stale")
        self.assertEqual(row.events.filter(kind="stale").count(), 1)
        self.assertEqual(row.decisions.count(), int(result[0] == 200))

    @skipUnlessDBFeature("has_select_for_update")
    def test_competing_new_requests_create_one_open_record(self):
        GalleryClientOwner.objects.create(gallery=self.gallery, user=self.other)
        other_url = reverse("galleries:request_gallery_deletion", args=[self.second.pk])
        result = self.compete((self.owner, self.url, self.data),
                              (self.other, other_url, self.data | {"submission_id": str(uuid4())}))
        self.assertCountEqual(result, [200, 409])
        self.assertEqual(self.gallery.deletion_requests.get().events.get().kind, "opened")

    def execution_pair(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.internal_ops.models import Department
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        self.gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        self.gallery.retention_until = timezone.localdate() - timedelta(days=1)
        self.gallery.save(update_fields=["retention_type", "retention_until"])
        row = self.submit()
        vote = reverse("galleries:decide_gallery_deletion", args=[self.invite.pk, row.pk])
        consent = {"confirm": "yes", "ownership_revision": "0"}
        self.assertEqual(self.client.post(vote, consent | {"decision": "approve"}).json()["status"], "review")
        revoke = reverse("galleries:withdraw_deletion_consent", args=[self.invite.pk, row.pk])
        execute = reverse("galleries:review_gallery_deletion", args=[self.gallery.public_id, row.pk])
        return row, (self.owner, revoke, consent), (self.studio, execute, consent | {
            "action": "execute", "retention_confirmed": "yes", "gallery_name": self.gallery.name})

    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_concurrent_execution_and_revocation_have_one_winner(self):
        row, revoke, execute = self.execution_pair()
        with patch("apps.galleries.deletion_review.enqueue_gallery_storage_cleanup") as cleanup:
            result = self.compete(revoke, execute)
            self.assertCountEqual(result, [200, 404])
            row.refresh_from_db()
            executed = result[1] == 200
            self.assertEqual(row.status, "executed" if executed else "revoked")
            self.assertEqual(cleanup.call_count, int(executed))
            self.assertEqual(Gallery.objects.filter(pk=self.gallery.pk).exists(), not executed)
            self.assertEqual(row.events.filter(kind__in=["revoked", "executed"]).count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True, GALLERY_STORAGE_BACKEND="b2",
                       GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_duplicate_execution_commits_one_ledger_and_dispatch(self):
        row, _, execute = self.execution_pair()
        self.add_original()
        with patch("apps.galleries.tasks.cleanup_gallery_storage_objects.apply_async") as dispatch:
            self.assertEqual(self.compete(execute, execute), [200, 200])
            dispatch.assert_called_once_with(retry=False)
        self.assertEqual(row.events.filter(kind="executed").count(), 1)
        self.assertFalse(Gallery.objects.filter(pk=self.gallery.pk).exists())
        self.assertEqual(GalleryStorageDeletion.objects.filter(gallery_id=self.gallery.pk).count(), 4)

    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_decline_and_execute_have_one_terminal_event(self):
        row, _, execute = self.execution_pair()
        decline = (self.studio, execute[1], execute[2] | {"action": "decline"})
        with patch("apps.galleries.deletion_review.enqueue_gallery_storage_cleanup") as cleanup:
            results = self.compete(decline, execute)
        self.assertCountEqual(results, [200, 404])
        row.refresh_from_db()
        executed = results[1] == 200
        self.assertEqual(row.status, "executed" if executed else "declined")
        self.assertEqual(cleanup.call_count, int(executed))
        self.assertEqual(row.events.filter(kind__in=["executed", "declined"]).count(), 1)
        self.assertEqual(Gallery.objects.filter(pk=self.gallery.pk).exists(), not executed)

    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(GALLERY_DELETION_EXECUTION_ENABLED=True)
    def test_retention_extension_serializes_with_execution(self):
        from datetime import timedelta
        from django.utils import timezone
        row, _, execute = self.execution_pair()
        future = timezone.localdate() + timedelta(days=7)
        extend = (self.studio, execute[1], execute[2] | {
            "action": "set_retention", "retention_until": future.isoformat()})
        with patch("apps.galleries.deletion_review.enqueue_gallery_storage_cleanup") as cleanup:
            results = self.compete(extend, execute)
        self.assertIn(results, ([200, 409], [404, 200]))
        row.refresh_from_db()
        executed = results[1] == 200
        self.assertEqual(cleanup.call_count, int(executed))
        self.assertEqual(row.status, "executed" if executed else "review")
        self.assertEqual(row.events.filter(kind="executed").count(), int(executed))
        if executed:
            self.assertFalse(Gallery.objects.filter(pk=self.gallery.pk).exists())
        else:
            self.gallery.refresh_from_db()
            self.assertEqual(self.gallery.retention_until, future)

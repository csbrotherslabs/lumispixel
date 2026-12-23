from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from apps.galleries.models import (
    Gallery, GalleryActivity, GalleryClientOwner, GalleryDeletionEvent, GalleryDeletionRequest,
    GalleryInvitation, GalleryOwnershipNomination, GalleryStorageDeletion,
)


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

    def test_evidence_survives_gallery_cascade(self):
        row = self.submit()
        public_id = self.gallery.public_id
        self.gallery.delete()
        row.refresh_from_db()
        self.assertIsNone(row.gallery_id)
        self.assertEqual(row.gallery_public_id, public_id)
        self.assertEqual(row.events.get().kind, "opened")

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

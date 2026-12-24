"""Batch D behavior, including refusal to execute destructive operations."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase
from django.urls import reverse
from unittest.mock import patch
from django.utils import timezone

from apps.visual_search.models import ClientBiometricDeletionRequest, ClientSelfieSearchPermission
from .governance import decide_approval
from .iw13_access import visible_cases
from .iw13_governance import (account_erasure_status, biometric_status, close_review, configure_review, resolve_review,
                              retention_review_plan, set_retention_hold, submit_privacy_request, reconcile_biometric_intake, governance_queue)
from .iw13_models import PrivacyRequest
from .iw13_services import assign_case, link_evidence, open_case, request_remediation
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole, SupportTicket

User = get_user_model()


class GovernanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw13d-admin@example.test")
        cls.admin2 = User.objects.create_superuser(email="iw13d-admin2@example.test")
        cls.customer = User.objects.create_user(email="iw13d-customer@example.test", email_verified=True,
                                               account_status=User.AccountStatus.ACTIVE)
        for name, code in (("owner", "trust-safety"), ("peer", "trust-safety"), ("executive", "executive")):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=name, code="iw13d-"+name, department=dept)
            user = User.objects.create_user(email=name+"@iw13d.example.test", email_verified=True,
                                           account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, employee_id="iw13d-"+name, role=role, department=dept,
                                           status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, name, user)
        cls.ticket = SupportTicket.objects.create(requester=cls.customer, category="account",
                                                 subject="Private subject", description="Private body")
        cls.bio = ClientBiometricDeletionRequest.objects.create(user=cls.customer)

    def intake(self, biometric=False):
        kwargs = {"biometric_request_id": self.bio.pk} if biometric else {"ticket_id": self.ticket.pk}
        pk = submit_privacy_request(self.customer, kind="erasure", **kwargs)
        return assign_case(self.admin, "privacy", pk, assignee_id=self.owner.employee_profile.pk, expected_revision=0)

    def approve(self, case, name, actor=None):
        proposal = request_remediation(actor or self.owner, name, case.pk,
            kind="privacy_review" if name == "privacy" else "policy_review", expected_revision=case.revision)
        decide_approval(approval=proposal.approval, reviewer_user=self.executive,
                        reviewer_employee=self.executive.employee_profile, decision="approved", note="Scope reviewed.")
        return proposal

    def retention(self):
        case = open_case(self.admin, "compliance", "retention")
        return configure_review(self.admin, "compliance", case.pk, expected_revision=0,
                                deadline_days=20, data_class="gallery", retention_days=120)

    def test_subject_intake_idempotent_scoped_and_no_raw_data(self):
        pk = submit_privacy_request(self.customer, kind="access", ticket_id=self.ticket.pk)
        self.assertEqual(pk, submit_privacy_request(self.customer, kind="access", ticket_id=self.ticket.pk))
        self.assertEqual(PrivacyRequest.objects.count(), 1)
        self.assertFalse(visible_cases(self.owner, "privacy").exists())
        self.assertFalse(visible_cases(self.customer, "privacy").exists())
        with self.assertRaises(PermissionDenied):
            submit_privacy_request(self.peer, kind="access", ticket_id=self.ticket.pk)
        with self.assertRaises(PermissionDenied):
            submit_privacy_request(self.customer, kind="correction", ticket_id=self.ticket.pk)
        event = InternalAuditEvent.objects.get(action="iw13.privacy.governance_intake")
        self.assertNotIn("Private", str(event.metadata))
        self.assertNotIn(self.ticket.reference, str(event.metadata))

    def test_unverified_identity_and_unattached_shell_cannot_advance(self):
        User.objects.filter(pk=self.customer.pk).update(email_verified=False)
        with self.assertRaises(PermissionDenied):
            submit_privacy_request(self.customer, kind="erasure", biometric_request_id=self.bio.pk)
        shell = open_case(self.owner, "privacy", "erasure")
        with self.assertRaises(ValueError):
            configure_review(self.owner, "privacy", shell.pk, expected_revision=0, deadline_days=10)
        with self.assertRaises(ValueError):
            request_remediation(self.owner, "privacy", shell.pk, kind="privacy_review", expected_revision=0)

    def test_privacy_referral_does_not_claim_fulfillment(self):
        row = self.intake()
        with self.assertRaises(PermissionDenied):
            configure_review(self.peer, "privacy", row.pk, expected_revision=row.revision, deadline_days=30)
        row = configure_review(self.owner, "privacy", row.pk, expected_revision=row.revision, deadline_days=30)
        self.assertEqual(row.due_at, self.ticket.created_at + timedelta(days=30))
        with self.assertRaises(PermissionDenied):
            resolve_review(self.owner, "privacy", row.pk, expected_revision=row.revision)
        self.approve(row, "privacy")
        row = resolve_review(self.owner, "privacy", row.pk, expected_revision=row.revision)
        self.assertEqual(row.disposition, "referred")
        with self.assertRaises(PermissionDenied):
            close_review(self.owner, "privacy", row.pk, expected_revision=row.revision)
        row = close_review(self.admin, "privacy", row.pk, expected_revision=row.revision)
        self.assertEqual(row.status, "closed")
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, "open")
        self.assertTrue(User.objects.filter(pk=self.customer.pk).exists())


    def test_account_erasure_referral_preserves_ownership_and_access(self):
        from apps.accounts.models import PhotographerProfile
        from apps.galleries.models import Gallery, GalleryClientOwner, GalleryInvitation
        from apps.notifications.models import Notification
        studio = PhotographerProfile.objects.create(user=self.peer, slug="erasure-iw13")
        gallery = Gallery.objects.create(photographer=studio, name="Retained", slug="retained")
        GalleryClientOwner.objects.create(gallery=gallery, user=self.customer)
        GalleryInvitation.objects.create(gallery=gallery, email=self.customer.email, client_name="Owner")
        pk = submit_privacy_request(self.customer, kind="account_erasure", ticket_id=self.ticket.pk)
        self.assertEqual(pk, submit_privacy_request(self.customer, kind="account_erasure", ticket_id=self.ticket.pk))
        with self.assertRaises(PermissionDenied):
            submit_privacy_request(self.peer, kind="account_erasure", ticket_id=self.ticket.pk)
        row = assign_case(self.admin, "privacy", pk, assignee_id=self.owner.employee_profile.pk, expected_revision=0)
        self.assertEqual(account_erasure_status(self.owner, row.pk)["final_client_ownerships"], 1)
        with self.assertRaises(PermissionDenied):
            account_erasure_status(self.peer, row.pk)
        row = configure_review(self.owner, "privacy", row.pk, expected_revision=row.revision, deadline_days=30)
        self.approve(row, "privacy")
        row = resolve_review(self.owner, "privacy", row.pk, expected_revision=row.revision)
        self.assertEqual(row.disposition, "referred")
        self.assertTrue(User.objects.filter(pk=self.customer.pk).exists())
        self.assertTrue(GalleryClientOwner.objects.filter(gallery=gallery, user=self.customer).exists())
        self.assertEqual(gallery.invitations.count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.customer, title="Privacy request update").count(), 1)

    def test_account_erasure_cannot_use_biometric_source(self):
        with self.assertRaises(PermissionDenied):
            submit_privacy_request(self.customer, kind="account_erasure", biometric_request_id=self.bio.pk)

    def test_biometric_requires_existing_verified_completion(self):
        row = self.intake(biometric=True)
        ClientSelfieSearchPermission.objects.create(user=self.customer, policy_version="1", granted_at=timezone.now())
        self.assertTrue(biometric_status(self.owner, row.pk)["unwithdrawn_consent_record"])
        with self.assertRaises(PermissionDenied):
            biometric_status(self.peer, row.pk)
        row = configure_review(self.owner, "privacy", row.pk, expected_revision=row.revision, deadline_days=30)
        self.approve(row, "privacy")
        with self.assertRaises(ValueError):
            resolve_review(self.owner, "privacy", row.pk, expected_revision=row.revision)
        ClientBiometricDeletionRequest.objects.filter(pk=self.bio.pk).update(status="completed", completed_at=timezone.now())
        with self.assertRaises(ValueError):
            resolve_review(self.owner, "privacy", row.pk, expected_revision=row.revision)
        ClientBiometricDeletionRequest.objects.filter(pk=self.bio.pk).update(
            scope_verified_at=timezone.now(), scope_verified_by=self.admin)
        row = resolve_review(self.owner, "privacy", row.pk, expected_revision=row.revision)
        self.assertEqual(row.disposition, "verified_scope")

    def test_retention_versions_hold_and_stale_review(self):
        row = self.retention()
        second = self.retention()
        self.assertEqual((row.policy_version, second.policy_version), (1, 2))
        plan = retention_review_plan(self.admin, row.pk)
        self.assertFalse(plan["disposal_authorized"])
        self.assertFalse(plan["review_complete"])
        with self.assertRaises(ValueError):
            request_remediation(self.admin, "compliance", row.pk, kind="policy_review", expected_revision=row.revision)
        event = InternalAuditEvent.objects.create(category="support", action="internal.ticket.view",
            target_type="support_ticket", target_id=self.ticket.reference, summary="Viewed ticket")
        link_evidence(self.admin, "compliance", row.pk, event_id=event.pk)
        row.refresh_from_db()
        self.approve(row, "compliance", self.admin)
        row = set_retention_hold(self.admin, row.pk, expected_revision=row.revision, active=True)
        self.assertTrue(retention_review_plan(self.admin, row.pk)["hold_active"])
        with self.assertRaises(ValueError):
            resolve_review(self.admin, "compliance", row.pk, expected_revision=row.revision)
        with self.assertRaises(PermissionDenied):
            set_retention_hold(self.admin, row.pk, expected_revision=row.revision, active=False)
        row = set_retention_hold(self.admin2, row.pk, expected_revision=row.revision, active=False)
        with self.assertRaises(PermissionDenied):
            resolve_review(self.admin, "compliance", row.pk, expected_revision=row.revision)
        self.approve(row, "compliance", self.admin)
        row = resolve_review(self.admin, "compliance", row.pk, expected_revision=row.revision)
        with self.assertRaises(PermissionDenied):
            close_review(self.admin, "compliance", row.pk, expected_revision=row.revision)
        row = close_review(self.admin2, "compliance", row.pk, expected_revision=row.revision)
        self.assertFalse(retention_review_plan(self.admin, row.pk)["disposal_authorized"])

    def test_signed_support_intake_http(self):
        from apps.core.support_context import new_reply_token
        url = reverse("support_ticket_detail", args=[self.ticket.reference])
        data = {"action": "privacy_request", "kind": "access", "reply_token": new_reply_token(self.customer, self.ticket, "privacy_request")}
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.customer)
        self.assertEqual(csrf_client.post(url, data).status_code, 403)
        self.client.force_login(self.peer)
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(url, {**data, "reply_token": ""}).status_code, 400)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), self.client.post(url, data).json())
        self.assertFalse(self.ticket.comments.exists())

    def test_native_biometric_capture_and_reconciliation(self):
        self.client.force_login(self.customer)
        url = reverse("visual_search:selfie-deletion")
        with patch("apps.visual_search.deletion_service.send_deletion_notice"), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["request_id"], self.bio.pk)
        row = PrivacyRequest.objects.get(biometric_request=self.bio)
        with self.assertRaises(PermissionDenied):
            reconcile_biometric_intake(self.peer, self.bio.pk)
        self.assertEqual(reconcile_biometric_intake(self.admin, self.bio.pk), row.pk)

    def test_overdue_queue_and_hold_across_versions(self):
        row = self.intake()
        row = configure_review(self.owner, "privacy", row.pk, expected_revision=row.revision, deadline_days=1)
        PrivacyRequest.objects.filter(pk=row.pk).update(due_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual([r["id"] for r in governance_queue(self.owner, "privacy", overdue=True)], [row.pk])
        self.assertEqual(list(governance_queue(self.peer, "privacy", overdue=True)), [])
        first, second = self.retention(), self.retention()
        set_retention_hold(self.admin, first.pk, expected_revision=first.revision, active=True)
        self.assertTrue(retention_review_plan(self.admin, second.pk)["hold_active"])

    def test_capture_failure_does_not_break_native_deletion(self):
        self.client.force_login(self.customer)
        url = reverse("visual_search:selfie-deletion")
        with patch("apps.visual_search.deletion_service.send_deletion_notice"), patch(
            "apps.internal_ops.iw13_governance.capture_biometric_intake", side_effect=RuntimeError("Synthetic failure")
        ), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url)
        self.assertEqual(response.status_code, 202)
        self.assertTrue(ClientBiometricDeletionRequest.objects.filter(pk=self.bio.pk).exists())
        self.assertFalse(PrivacyRequest.objects.filter(biometric_request=self.bio).exists())
        reconcile_biometric_intake(self.admin, self.bio.pk)
        self.assertTrue(PrivacyRequest.objects.filter(biometric_request=self.bio).exists())

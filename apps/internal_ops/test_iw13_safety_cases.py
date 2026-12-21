"""Batch C support, case isolation and review-only policy decisions."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from .access import Capability, has_capability
from .audit_permissions import visible_audit_events
from .governance import decide_approval
from .iw13_access import visible_cases
from .iw13_models import SafetyReferral, TrustSafetyCase
from .iw13_safety import advance_case, promote_referral, read_referral, refer_ticket, referral_controls, visible_referrals
from .iw13_services import assign_case, link_evidence, open_case, request_remediation
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole, SupportTicket
from .ticket_views import _version

User = get_user_model()


class SafetyCasesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw13c-admin@example.test")
        cls.customer = User.objects.create_user(email="iw13c-customer@example.test", email_verified=True)
        for name, code in (("owner", "trust-safety"), ("peer", "trust-safety"), ("exec", "executive"),
                           ("support", "customer-support"), ("engineer", "engineering")):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=name, code="iw13c-"+name, department=dept)
            user = User.objects.create_user(email=name+"@iw13c.example.test", email_verified=True,
                                            account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, employee_id="iw13c-"+name, role=role, department=dept,
                                           status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, name, user)
        cls.ticket = SupportTicket.objects.create(requester=cls.customer, category="safety",
            subject="Private report subject", description="Private report body", related_url="https://example.test/private")

    def referral(self, kind="copyright"):
        refer_ticket(self.support, self.ticket.pk, kind=kind)
        return SafetyReferral.objects.get(ticket=self.ticket)

    def case(self):
        return promote_referral(self.owner, self.referral().pk)

    def advance(self, case, operation, actor=None, **kwargs):
        return advance_case(actor or self.owner, case.pk, expected_revision=case.revision, operation=operation, **kwargs)

    def authorize_source(self):
        SupportTicket.objects.filter(pk=self.ticket.pk).update(assignee=self.owner.employee_profile,
            queue=self.owner.employee_profile.department)

    def propose(self, case):
        return request_remediation(self.owner, "safety", case.pk, kind="safety_review", expected_revision=case.revision)

    def approve(self, proposal):
        return decide_approval(approval=proposal.approval, reviewer_user=self.exec,
            reviewer_employee=self.exec.employee_profile, decision="approved", note="Scope reviewed.")

    def test_referral_authorization_dedup_and_minimal_receipt(self):
        for actor in (self.owner, self.exec, self.engineer, self.customer):
            self.assertFalse(has_capability(actor, Capability.IW13_SAFETY_REFER))
            with self.assertRaises(PermissionDenied):
                refer_ticket(actor, self.ticket.pk, kind="fraud")
        referral = self.referral()
        self.assertIsNone(refer_ticket(self.support, self.ticket.pk, kind="copyright"))
        with self.assertRaises(ValueError):
            refer_ticket(self.support, self.ticket.pk, kind="fraud")
        self.assertEqual(SafetyReferral.objects.count(), 1)
        self.assertEqual(referral_controls(self.support, self.ticket.pk), {"safety_referred": True, "safety_referral_choices": ()})
        self.assertFalse(TrustSafetyCase.objects.exists())
        self.assertEqual(set(visible_referrals(self.owner).get()), {"id", "kind", "created_at"})
        self.assertFalse(visible_referrals(self.support).exists())
        self.assertEqual({field.name for field in referral._meta.fields},
            {"id", "ticket", "case", "kind", "created_by", "created_at"})
        event = InternalAuditEvent.objects.get(action="internal.ticket.safety_referral")
        self.assertEqual(event.target_id, self.ticket.reference)
        self.assertNotIn(str(referral.pk), str(event.metadata))

    def test_final_and_duplicate_tickets_rejected(self):
        for values in ({"status": "closed"}, {"status": "open", "duplicate_of_id": self.ticket.pk}):
            SupportTicket.objects.filter(pk=self.ticket.pk).update(**values)
            with self.assertRaises(ValueError):
                self.referral()
        self.assertFalse(SafetyReferral.objects.exists())

    def test_promotion_and_source_reauthorization(self):
        referral = self.referral()
        case = promote_referral(self.owner, referral.pk)
        self.assertEqual(case.pk, promote_referral(self.owner, referral.pk).pk)
        self.assertFalse(visible_cases(self.support, "safety").exists())
        self.assertFalse(visible_referrals(self.peer).exists())
        with self.assertRaises(PermissionDenied):
            promote_referral(self.peer, referral.pk)
        for actor in (self.peer, self.support, self.exec):
            with self.assertRaises(PermissionDenied):
                read_referral(actor, case.pk)
        receipt = read_referral(self.owner, case.pk)
        self.assertIsNone(receipt["ticket_reference"])
        self.assertTrue(receipt["source_available"])
        SupportTicket.objects.filter(pk=self.ticket.pk).update(assignee=self.owner.employee_profile,
            queue=self.owner.employee_profile.department)
        self.assertEqual(read_referral(self.owner, case.pk)["ticket_reference"], self.ticket.reference)
        SupportTicket.objects.filter(pk=self.ticket.pk).update(assignee=None)
        self.assertIsNone(read_referral(self.owner, case.pk)["ticket_reference"])
        self.ticket.delete()
        self.assertFalse(read_referral(self.owner, case.pk)["source_available"])
        self.assertEqual(TrustSafetyCase.objects.count(), 1)

    def test_signed_support_action_and_permission(self):
        url = reverse("internal_ops:ticket_detail", kwargs={"reference": self.ticket.reference})
        self.client.force_login(self.support)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.support)
        self.assertEqual(csrf_client.post(url, {"action": "safety_referral", "kind": "fraud"}).status_code, 403)
        self.assertEqual(self.client.post(url, {"action": "safety_referral", "kind": "fraud"}).status_code, 302)
        self.assertFalse(SafetyReferral.objects.exists())
        version = signing.dumps(_version(self.ticket), salt="support.ticket.version")
        self.assertEqual(self.client.post(url, {"action": "safety_referral", "kind": "fraud", "version": version}).status_code, 302)
        self.assertEqual(SafetyReferral.objects.get().kind, "fraud")
        self.assertFalse(TrustSafetyCase.objects.exists())
        self.client.force_login(self.owner)
        self.assertIn(self.client.post(url, {"action": "safety_referral", "kind": "fraud", "version": version}).status_code, (403, 404))

    def test_governed_lifecycle_no_execution(self):
        case = self.case()
        with self.assertRaises(ValueError):
            self.propose(case)
        case = self.advance(case, "acknowledge", severity="medium")
        with self.assertRaises(ValueError):
            advance_case(self.owner, case.pk, expected_revision=0, operation="escalate", severity="high")
        case = self.advance(case, "escalate", severity="high")
        with self.assertRaises(PermissionDenied):
            self.advance(case, "resolve", disposition="referred")
        with self.assertRaises(ValueError):
            self.propose(case)
        self.authorize_source()
        proposal = self.propose(case)
        self.approve(proposal)
        case = self.advance(case, "record_review")
        self.assertEqual(case.reviewed_remediation_id, proposal.pk)
        case = self.advance(case, "resolve", disposition="referred")
        with self.assertRaises(PermissionDenied):
            self.advance(case, "close")
        case = self.advance(case, "close", actor=self.admin)
        self.assertEqual(case.status, "closed")
        proposal.approval.refresh_from_db()
        self.assertEqual(proposal.approval.status, "approved")
        from .governance import mark_approval_executed
        with self.assertRaises((PermissionError, PermissionDenied, ValueError)):
            mark_approval_executed(approval=proposal.approval, executor_user=self.admin, executor_employee=None, execution_note="Not authorized")
        self.ticket.refresh_from_db()
        self.customer.refresh_from_db()
        self.assertEqual(self.ticket.status, "open")
        self.assertTrue(self.customer.is_active)
        with self.assertRaises(ValueError):
            assign_case(self.admin, "safety", case.pk, assignee_id=None, expected_revision=case.revision)
        self.assertEqual(InternalAuditEvent.objects.filter(action="iw13.safety.transition").count(), 5)

    def test_review_stale_after_evidence_change(self):
        case = self.case()
        case = self.advance(case, "acknowledge", severity="high")
        self.authorize_source()
        proposal = self.propose(case)
        # Use a known source accessible to the superuser, not a case's own audit.
        event = InternalAuditEvent.objects.create(category="support", action="internal.ticket.view",
            target_type="support_ticket", target_id=self.ticket.reference, summary="Viewed ticket")
        link_evidence(self.admin, "safety", case.pk, event_id=event.pk)
        case.refresh_from_db()
        self.assertNotEqual(case.revision, proposal.case_revision)
        with self.assertRaises((PermissionError, PermissionDenied, ValueError)):
            self.approve(proposal)
        with self.assertRaises(PermissionDenied):
            self.advance(case, "record_review")

    def test_source_revocation_blocks_positive_review(self):
        case = self.advance(self.case(), "acknowledge", severity="high")
        self.authorize_source()
        proposal = self.propose(case)
        SupportTicket.objects.filter(pk=self.ticket.pk).update(assignee=None)
        with self.assertRaises(PermissionError):
            self.approve(proposal)
        proposal.approval.refresh_from_db()
        self.assertEqual(proposal.approval.status, "pending")

    def test_review_audit_loss_and_source_loss_fail_closed(self):
        case = self.advance(self.case(), "acknowledge", severity="high")
        self.authorize_source()
        proposal = self.propose(case)
        self.approve(proposal)
        case = self.advance(case, "record_review")
        InternalAuditEvent.objects.filter(action="approval.request.approved", target_id=proposal.approval.reference).delete()
        with self.assertRaises(PermissionDenied):
            self.advance(case, "resolve", disposition="referred")
        self.ticket.delete()
        with self.assertRaises(ValueError):
            self.advance(case, "resolve", disposition="not_substantiated")

    def test_report_not_proof_and_bare_case_cannot_resolve(self):
        bare = open_case(self.owner, "safety", "spam")
        bare = self.advance(bare, "acknowledge", severity="low")
        with self.assertRaises(ValueError):
            self.advance(bare, "resolve", disposition="not_substantiated")
        own_event = InternalAuditEvent.objects.get(action="iw13.safety.open", target_id=bare.pk.hex)
        with self.assertRaises(PermissionDenied):
            link_evidence(self.owner, "safety", bare.pk, event_id=own_event.pk)
        case = self.case()
        case = self.advance(case, "acknowledge", severity="low")
        self.assertEqual(self.advance(case, "resolve", disposition="not_substantiated").disposition, "not_substantiated")

    def test_audit_scope_and_atomic_rollback(self):
        referral = self.referral()
        with patch("apps.internal_ops.iw13_safety._audit", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                promote_referral(self.owner, referral.pk)
        referral.refresh_from_db()
        self.assertIsNone(referral.case_id)
        self.assertFalse(TrustSafetyCase.objects.exists())
        case = promote_referral(self.owner, referral.pk)
        self.advance(case, "acknowledge", severity="low")
        for actor in (self.peer, self.support, self.exec):
            self.assertFalse(visible_audit_events(actor, InternalAuditEvent.objects.all()).filter(target_id=case.pk.hex).exists())
        self.assertEqual(visible_audit_events(self.owner, InternalAuditEvent.objects.all()).filter(target_id=case.pk.hex).count(), 3)

    def test_invalid_database_state_rejected(self):
        case = self.case()
        with self.assertRaises(IntegrityError), transaction.atomic():
            TrustSafetyCase.objects.filter(pk=case.pk).update(status="reviewed")
        with self.assertRaises(IntegrityError), transaction.atomic():
            SafetyReferral.objects.filter(case=case).update(kind="unknown")

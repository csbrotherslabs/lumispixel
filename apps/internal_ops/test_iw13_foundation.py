"""Batch A contracts; no customer data or external integrations."""
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .access import Capability, has_capability
from .approval_permissions import visible_approvals
from .approval_validation import has_review_evidence
from .audit_permissions import customer_view_events, visible_audit_events, project_event
from .employee_services import _privileged_assignment, can_manage_employee_target
from .governance import (can_review_approval, cancel_approval, create_approval, decide_approval,
                         mark_approval_executed)
from .iw13_access import DOMAINS, visible_cases
from .iw13_models import EvidenceReference, RemediationAction, SecurityIncident
from .iw13_services import assign_case, link_evidence, open_case, read_evidence, request_remediation
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole
from .organization_services import can_edit_department, can_edit_role

User = get_user_model()


class IW13FoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw13-admin@example.test")
        cls.admin2 = User.objects.create_superuser(email="iw13-admin2@example.test")
        cls.users = {}
        for i, code in enumerate(("trust-safety", "trust-safety", "executive", "engineering",
                                  "customer-support", "human-resources", "finance", "ai-operations")):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW13 {i}", code=f"iw13-{i}", department=dept)
            user = User.objects.create_user(email=f"iw13-{i}@example.test", email_verified=True,
                                            account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, department=dept, role=role, employee_id=f"IW13-{i}",
                                           status=EmployeeProfile.Status.ACTIVE)
            cls.users[i] = user
        cls.investigator, cls.other, cls.executive = (cls.users[i] for i in range(3))
        cls.hr = cls.users[5]

    def open(self, name="security", kind="account"):
        return open_case(self.investigator, name, kind)

    def review(self, approval, reviewer, decision="approved"):
        return decide_approval(approval=approval, reviewer_user=reviewer,
                               reviewer_employee=getattr(reviewer, "employee_profile", None),
                               decision=decision, note="Scope reviewed.")

    def request(self, case, actor=None):
        return request_remediation(actor or self.investigator, "security", case.pk,
                                   kind="account_review", expected_revision=case.revision)

    def test_capability_matrix_and_privileged_assignment(self):
        for domain in DOMAINS.values():
            self.assertTrue(has_capability(self.investigator, domain.read))
            self.assertTrue(has_capability(self.investigator, domain.manage))
            for i in range(2, 8):
                self.assertFalse(has_capability(self.users[i], domain.read))
        self.assertTrue(has_capability(self.executive, Capability.IW13_REMEDIATION_REVIEW))
        self.assertFalse(has_capability(self.investigator, Capability.IW13_REMEDIATION_REVIEW))
        self.assertFalse(has_capability(self.investigator, Capability.AUTOMATION_READ))
        profile = self.investigator.employee_profile
        self.assertTrue(_privileged_assignment(profile.department, profile.role))
        self.assertFalse(can_manage_employee_target(self.hr, profile))
        self.assertFalse(can_edit_department(self.hr, self.hr.employee_profile, profile.department))
        self.assertFalse(can_edit_role(self.hr, self.hr.employee_profile, profile.role))
        self.assertFalse(has_capability(self.admin, "iw13.unknown"))

    def test_four_domain_types_and_assignment_scope(self):
        for name, kind in (("security", "account"), ("safety", "copyright"),
                           ("privacy", "erasure"), ("compliance", "retention")):
            with self.subTest(name=name):
                case = self.open(name, kind)
                self.assertEqual(case.assigned_to_id, self.investigator.employee_profile.pk)
                self.assertEqual(list(visible_cases(self.investigator, name)), [case])
                self.assertFalse(visible_cases(self.other, name).exists())
                self.assertFalse(visible_cases(self.executive, name).exists())
                self.assertTrue(visible_cases(self.admin, name).filter(pk=case.pk).exists())
                with self.assertRaises(PermissionDenied):
                    open_case(self.executive, name, kind)
        with self.assertRaises(ValueError):
            self.open("privacy", "account")
        with self.assertRaises(PermissionDenied):
            visible_cases(self.investigator, "arbitrary")

    def test_assignment_revision_and_stale_actor(self):
        case = self.open()
        with self.assertRaises(PermissionDenied):
            assign_case(self.investigator, "security", case.pk, assignee_id=self.other.employee_profile.pk,
                        expected_revision=0)
        with self.assertRaises(PermissionDenied):
            assign_case(self.admin, "security", case.pk, assignee_id=self.hr.employee_profile.pk,
                        expected_revision=0)
        changed = assign_case(self.admin, "security", case.pk, assignee_id=self.other.employee_profile.pk,
                              expected_revision=0)
        self.assertEqual(changed.revision, 1)
        self.assertFalse(visible_cases(self.investigator, "security").exists())
        self.assertTrue(visible_cases(self.other, "security").exists())
        with self.assertRaises(ValueError):
            assign_case(self.admin, "security", case.pk, assignee_id=None, expected_revision=0)
        EmployeeProfile.objects.filter(user=self.other).update(status=EmployeeProfile.Status.SUSPENDED)
        self.assertFalse(visible_cases(self.other, "security").exists())
        with self.assertRaises(PermissionDenied):
            open_case(self.other, "security", "account")

    def test_account_state_and_password_reset(self):
        self.open()
        for changes in ({"account_status": User.AccountStatus.RESTRICTED},
                        {"required_password_reset": True}, {"email_verified": False}):
            User.objects.filter(pk=self.investigator.pk).update(
                account_status=User.AccountStatus.ACTIVE, required_password_reset=False, email_verified=True)
            User.objects.filter(pk=self.investigator.pk).update(**changes)
            self.assertFalse(visible_cases(self.investigator, "security").exists())
            with self.assertRaises(PermissionDenied):
                self.open()

    def test_case_audit_positive_projection_and_legacy_unchanged(self):
        case = self.open()
        event = InternalAuditEvent.objects.get(action="iw13.security.open")
        self.assertEqual(event.target_id, case.pk.hex)
        self.assertTrue(visible_audit_events(self.investigator, InternalAuditEvent.objects.all()).filter(pk=event.pk).exists())
        for user in (self.other, self.executive, self.hr):
            self.assertFalse(visible_audit_events(user, InternalAuditEvent.objects.all()).filter(pk=event.pk).exists())
        self.assertNotIn("actor_user_id", project_event(event)["metadata"])
        old = InternalAuditEvent.objects.create(category="access", action="internal.dashboard.view",
            target_type="internal_workspace", actor=self.executive.employee_profile, summary="old")
        self.assertTrue(visible_audit_events(self.executive, InternalAuditEvent.objects.all()).filter(pk=old.pk).exists())
        forged = InternalAuditEvent.objects.create(category="customer", action="iw13.security.open",
            target_type="iw13_security_incident", target_id=case.pk.hex, summary="malformed")
        self.assertFalse(visible_audit_events(self.investigator, InternalAuditEvent.objects.all()).filter(pk=forged.pk).exists())
        # Retain old privileged access to pre-IW13 audit records.
        self.assertTrue(visible_audit_events(self.admin, InternalAuditEvent.objects.all()).filter(pk=old.pk).exists())

    def test_evidence_idempotence_case_boundary_and_source_recheck(self):
        case = self.open()
        event = InternalAuditEvent.objects.get(action="iw13.security.open")
        ref = link_evidence(self.investigator, "security", case.pk, event_id=event.pk)
        self.assertEqual(ref.pk, link_evidence(self.investigator, "security", case.pk, event_id=event.pk).pk)
        self.assertEqual(EvidenceReference.objects.count(), 1)
        result = read_evidence(self.investigator, "security", case.pk, ref.pk)
        self.assertEqual(set(result), {"reference", "category", "action", "occurred_at"})
        self.assertEqual(InternalAuditEvent.objects.filter(action="iw13.security.evidence_read").count(), 1)
        other = open_case(self.other, "security", "media")
        with self.assertRaises(PermissionDenied):
            read_evidence(self.other, "security", other.pk, ref.pk)
        with self.assertRaises(PermissionDenied):
            link_evidence(self.other, "security", other.pk, event_id=event.pk)
        # Admin can link a source the investigator may not read.
        private = InternalAuditEvent.objects.create(category="employee", action="employee.updated",
            target_type="employee_profile", target_id="restricted", summary="restricted")
        private_ref = link_evidence(self.admin, "security", case.pk, event_id=private.pk)
        with self.assertRaises(PermissionDenied):
            read_evidence(self.investigator, "security", case.pk, private_ref.pk)
        private.delete()
        private_ref.refresh_from_db()
        self.assertIsNone(private_ref.source_event_id)
        with self.assertRaises(PermissionDenied):
            read_evidence(self.admin, "security", case.pk, private_ref.pk)

    def test_database_constraints_reject_malformed_and_cross_domain_records(self):
        sec = self.open()
        safety = self.open("safety", "abuse")
        for values in ({}, {"security_incident": sec, "safety_case": safety}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                EvidenceReference.objects.create(**values)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RemediationAction.objects.create(security_incident=sec, kind="privacy_review", case_revision=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SecurityIncident.objects.create(kind="unchecked")
        with self.assertRaises(ValueError):
            request_remediation(self.investigator, "security", sec.pk, kind="privacy_review", expected_revision=0)

    def test_review_only_approval_binding_visibility_and_no_execution(self):
        case = self.open()
        action = self.request(case)
        approval = action.approval
        self.assertEqual(approval.kind, ApprovalRequest.Kind.IW13_REMEDIATION)
        self.assertEqual(self.request(case).pk, action.pk)
        self.assertEqual(RemediationAction.objects.count(), 1)
        for user in (self.investigator, self.executive, self.admin):
            self.assertTrue(visible_approvals(user).filter(pk=approval.pk).exists())
        for user in (self.other, self.hr, self.users[3]):
            self.assertFalse(visible_approvals(user).filter(pk=approval.pk).exists())
        with self.assertRaises(PermissionError):
            self.review(approval, self.investigator)
        self.review(approval, self.executive)
        approval.refresh_from_db()
        self.assertEqual(approval.status, "approved")
        self.assertTrue(has_review_evidence(approval))
        with self.assertRaises(PermissionError):
            mark_approval_executed(approval=approval, executor_user=self.admin,
                                   executor_employee=None, execution_note="execute")
        self.assertEqual(ApprovalRequest.objects.get(pk=approval.pk).status, "approved")

    def test_remediation_audit_never_cross_links_and_notes_are_fixed(self):
        case = self.open()
        approval = self.request(case).approval
        other = self.open("security", "media")
        event = InternalAuditEvent.objects.get(action="approval.request.create", target_id=approval.reference)
        with self.assertRaises(PermissionDenied):
            link_evidence(self.admin, "security", other.pk, event_id=event.pk)
        with self.assertRaises(ValueError):
            decide_approval(approval=approval, reviewer_user=self.executive,
                            reviewer_employee=self.executive.employee_profile,
                            decision="approved", note="arbitrary private information")
        with self.assertRaises(ValueError):
            cancel_approval(approval=approval, requester_user=self.investigator,
                            requester_employee=self.investigator.employee_profile, reason="private details")
        cancel_approval(approval=approval, requester_user=self.investigator,
                        requester_employee=self.investigator.employee_profile, reason="Proposal withdrawn.")
        approval.refresh_from_db()
        self.assertEqual(approval.status, "cancelled")
        self.assertEqual(approval.decision_note, "Proposal withdrawn.")

    def test_generic_and_forged_approval_rejected(self):
        department = self.executive.employee_profile.department
        data = dict(requester_user=self.investigator, requester_employee=self.investigator.employee_profile,
            kind=ApprovalRequest.Kind.OTHER, risk_level="high", title="Forged", reason="Test",
            target_type="iw13_remediation", target_id=uuid4().hex, approver_department=department)
        with self.assertRaises(ValueError):
            create_approval(**data)
        forged = ApprovalRequest.objects.create(**{**{k: v for k, v in data.items() if k != "requester_employee"},
            "requester": data["requester_employee"], "kind": ApprovalRequest.Kind.IW13_REMEDIATION})
        self.assertFalse(visible_approvals(self.executive).filter(pk=forged.pk).exists())
        self.assertFalse(can_review_approval(self.admin, None, forged))
        with self.assertRaises(PermissionError):
            self.review(forged, self.executive)

    def test_revision_change_hides_requester_approval_and_blocks_review(self):
        case = self.open()
        action = self.request(case)
        approval = action.approval
        assign_case(self.admin, "security", case.pk, assignee_id=self.other.employee_profile.pk, expected_revision=0)
        self.assertFalse(visible_approvals(self.investigator).filter(pk=approval.pk).exists())
        event = InternalAuditEvent.objects.get(action="approval.request.create", target_id=approval.reference)
        self.assertFalse(visible_audit_events(self.investigator, InternalAuditEvent.objects.all()).filter(pk=event.pk).exists())
        with self.assertRaises(PermissionError):
            self.review(approval, self.executive)
        self.assertEqual(ApprovalRequest.objects.get(pk=approval.pk).status, "pending")

    def test_existing_approval_routes_and_broad_role_do_not_bypass_iw13(self):
        case = self.open()
        approval = self.request(case).approval
        actor = self.users[3]
        role = actor.employee_profile.role
        InternalRole.objects.filter(pk=role.pk).update(is_executive=True)
        actor = User.objects.get(pk=actor.pk)
        self.assertTrue(has_capability(actor, Capability.APPROVAL_READ_ALL))
        self.assertFalse(has_capability(actor, Capability.IW13_REMEDIATION_REVIEW))
        self.assertFalse(visible_approvals(actor).filter(pk=approval.pk).exists())
        customer = User.objects.create_user(email="iw13-customer@example.test")
        ordinary = InternalAuditEvent.objects.create(category="customer", action="internal.customer.view",
            target_type="accounts.User", target_id=customer.pk, summary="ordinary")
        linked = InternalAuditEvent.objects.create(category="customer", action="internal.customer.view",
            target_type="accounts.User", target_id=customer.pk, summary="linked",
            metadata={"approval_reference": approval.reference})
        scope = visible_audit_events(actor, InternalAuditEvent.objects.all())
        self.assertTrue(scope.filter(pk=ordinary.pk).exists())
        self.assertFalse(scope.filter(pk=linked.pk).exists())
        self.assertTrue(customer_view_events(actor, customer.pk).filter(pk=ordinary.pk).exists())
        self.assertFalse(customer_view_events(actor, customer.pk).filter(pk=linked.pk).exists())
        url = reverse("internal_ops:approval_detail", args=[approval.reference])
        self.client.force_login(actor)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"action": "approved", "note": "Scope reviewed."}).status_code, 404)
        self.client.force_login(self.executive)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_review"])
        self.assertFalse(response.context["can_execute"])
        self.assertEqual(self.client.post(url, {"action": "approved", "note": "Scope reviewed."}).status_code, 302)
        approval.refresh_from_db()
        self.assertEqual(approval.status, "approved")

    def test_customer_history_and_notification_chrome_recheck_revoked_review_access(self):
        from apps.accounts.models import ClientProfile
        from apps.notifications.models import Notification
        from apps.notifications.visibility import visible_notifications
        from .customer_privacy import customer_audit_history

        approval = self.request(self.open()).approval
        customer = User.objects.create_user(email="iw13-history-customer@example.test")
        ClientProfile.objects.create(user=customer)
        linked = InternalAuditEvent.objects.create(category="customer", action="internal.customer.view",
            target_type="accounts.User", target_id=customer.pk, summary="Linked",
            metadata={"approval_reference": approval.reference})
        actor = self.executive
        Notification.objects.filter(recipient=actor).delete()
        notice = Notification.objects.create(recipient=actor, title="Review", message="Review",
            action_url=reverse("internal_ops:approval_detail", args=[approval.reference]),
            metadata={"approval_reference": approval.reference})
        self.client.force_login(actor)
        url = reverse("internal_ops:customer_detail", args=[customer.pk])
        response = self.client.get(url)
        self.assertContains(response, 'aria-label="Notifications, 1 unread"')
        self.assertIn(linked.pk, {row["pk"] for row in response.context["recent_customer_activity"]})
        self.assertIn(linked.pk, {row["event_id"] for row in customer_audit_history(actor, customer.pk)})

        # Preserve broad ordinary Executive capabilities while removing explicit
        # IW13 department authority; the original Python actor remains stale.
        engineering = self.users[3].employee_profile
        InternalRole.objects.filter(pk=engineering.role_id).update(is_executive=True)
        EmployeeProfile.objects.filter(user=actor).update(
            department=engineering.department, role=engineering.role)
        response = self.client.get(url)
        self.assertContains(response, 'aria-label="Notifications"')
        self.assertNotContains(response, 'aria-label="Notifications, 1 unread"')
        self.assertNotIn(linked.pk, {row["pk"] for row in response.context["recent_customer_activity"]})
        self.assertNotIn(linked.pk, {row["event_id"] for row in customer_audit_history(actor, customer.pk)})
        self.assertFalse(visible_notifications(actor).filter(pk=notice.pk).exists())

    def test_atomic_failure_rolls_back_case_and_remediation(self):
        with patch("apps.internal_ops.governance.record_audit", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                self.open()
        self.assertFalse(SecurityIncident.objects.exists())
        case = self.open()
        with patch("apps.internal_ops.governance.record_audit", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                self.request(case)
        self.assertFalse(RemediationAction.objects.exists())
        self.assertFalse(ApprovalRequest.objects.filter(kind=ApprovalRequest.Kind.IW13_REMEDIATION).exists())

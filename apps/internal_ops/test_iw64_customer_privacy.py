"""IW6.4 policy, scope, minimal projection and review evidence tests."""
from uuid import uuid4
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone
from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.dashboard.models import StudioMembership
from .access import Capability, has_capability
from .audit_permissions import customer_view_events, visible_audit_events
from .customer_privacy import (customer_profile, customer_workspace, customer_resource_workspace,
                               customer_support_summary, customer_audit_history)
from .customer_action_policy import lifecycle_request_preflight, lifecycle_review_preflight
from .approval_validation import request_digest
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole, InternalAuditEvent, SupportTicket


class CustomerPrivacyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("customer-support", "executive", "finance", "engineering", "ai-operations", "human-resources", "marketing"):
            dept, _ = Department.objects.get_or_create(code=code, defaults={"name": code})
            role = InternalRole.objects.create(code=f"iw64-{code}", name=code, department=dept)
            user = User.objects.create_user(email=f"iw64-{code}@example.invalid", password="test",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            EmployeeProfile.objects.create(user=user, employee_id=f"IW64-{code}", role=role,
                department=dept, status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code] = user
        cls.admin = User.objects.create_superuser(email="iw64-admin@example.invalid", password="test")
        def customer(label):
            return User.objects.create_user(email=f"iw64-{label}@example.invalid", password="test",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.owner = customer("owner")
        cls.member = customer("member")
        cls.other = customer("other")
        cls.bare = customer("bare")
        ClientProfile.objects.create(user=cls.owner, marketing_emails=True)
        cls.studio = PhotographerProfile.objects.create(user=cls.owner, slug="iw64-owner")
        cls.studio2 = PhotographerProfile.objects.create(user=cls.other, slug="iw64-other")
        StudioMembership.objects.create(user=cls.member, studio=cls.studio, status=StudioMembership.Status.ACTIVE)
        cls.support = cls.staff["customer-support"]
        cls.executive = cls.staff["executive"]
        cls.exec_profile = cls.executive.employee_profile
        cls.approval = ApprovalRequest.objects.create(requester_user=cls.executive, requester=cls.exec_profile,
            approver_department=cls.exec_profile.department, kind=ApprovalRequest.Kind.OTHER,
            title="Synthetic", reason="Synthetic")
        cls.good = InternalAuditEvent.objects.create(category="customer", action="internal.customer.view",
            target_type="accounts.User", target_id=str(cls.owner.pk), summary="PRIVATE RAW", reason="PRIVATE REASON",
            metadata={"secret":"PRIVATE TOKEN"})
        cls.linked = InternalAuditEvent.objects.create(category="customer", action="internal.customer.view",
            target_type="accounts.User", target_id=str(cls.owner.pk), summary="Linked",
            metadata={"approval_reference":cls.approval.reference})
        for category, action, target_type, target in (
            ("security","internal.customer.view","accounts.User",cls.owner.pk),
            ("customer","unknown","accounts.User",cls.owner.pk),
            ("customer","internal.customer.view","photographer_profile",cls.owner.pk),
            ("customer","internal.customer.view","accounts.User",cls.other.pk)):
            InternalAuditEvent.objects.create(category=category, action=action,target_type=target_type,
                                              target_id=str(target),summary="Unrelated")
        SupportTicket.objects.create(requester=cls.owner, category="other", subject="PRIVATE SUBJECT",
            description="PRIVATE BODY", queue=cls.exec_profile.department, assignee=cls.exec_profile)
        SupportTicket.objects.create(requester=cls.owner, category="other", subject="Unassigned", description="Test")
        SupportTicket.objects.create(requester=cls.other, category="other", subject="Other", description="Test",
            queue=cls.exec_profile.department, assignee=cls.exec_profile)

    def test_capability_matrix(self):
        new = {Capability.CUSTOMER_SECURITY_READ, Capability.CUSTOMER_NOTES_READ,
               Capability.CUSTOMER_NOTES_WRITE, Capability.CUSTOMER_LIFECYCLE_REQUEST,
               Capability.CUSTOMER_LIFECYCLE_EXECUTE, Capability.CUSTOMER_VERIFICATION_ASSIST,
               Capability.CUSTOMER_SEGMENTS_READ, Capability.PHOTOGRAPHER_READ}
        support = new - {Capability.CUSTOMER_SECURITY_READ, Capability.CUSTOMER_LIFECYCLE_EXECUTE,
                         Capability.CUSTOMER_VERIFICATION_ASSIST}
        for code, actor in self.staff.items():
            expected = support if code=="customer-support" else support|{Capability.CUSTOMER_SECURITY_READ} if code=="executive" else set()
            self.assertEqual({cap for cap in new if has_capability(actor,cap)}, expected)
        self.assertTrue(all(has_capability(self.admin,cap) for cap in new))
        self.assertFalse(has_capability(self.admin,"customer.unknown"))

    def test_contact_private_security_projection(self):
        support = customer_profile(self.support,self.owner.pk)
        self.assertEqual(support["email"],self.owner.email)
        self.assertNotIn("private",support)
        self.assertNotIn("security",support)
        executive = customer_profile(self.executive,self.owner.pk)
        self.assertTrue(executive["private"]["marketing_emails"])
        self.assertTrue(executive["security"]["email_verified"])
        self.assertNotIn("password",repr(executive).lower().replace("required_password_reset",""))
        self.assertIsNone(customer_profile(self.executive,self.member.pk)["private"]["marketing_emails"])

    def test_denial_before_target_and_noncustomer_concealment(self):
        for actor in (AnonymousUser(),self.bare,self.staff["finance"],self.staff["engineering"],self.staff["ai-operations"],self.staff["marketing"],self.staff["human-resources"]):
            for call in (lambda:customer_profile(actor,self.owner.pk),
                         lambda:customer_workspace(actor,self.owner.pk,self.studio.pk),
                         lambda:customer_support_summary(actor,self.owner.pk),
                         lambda:customer_audit_history(actor,self.owner.pk)):
                with self.assertRaises(PermissionDenied):
                    call()
        self.assertIsNone(customer_profile(self.support,self.bare.pk))
        self.assertIsNone(customer_profile(self.support,uuid4()))

    def test_stale_role_revocation(self):
        actor=self.support
        profile=actor.employee_profile
        InternalRole.objects.filter(pk=profile.role_id).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            customer_profile(actor,self.owner.pk)

    def test_workspace_relationship_not_tenant_authority(self):
        self.assertEqual(customer_workspace(self.support,self.owner.pk,self.studio.pk).relationship,"owner")
        self.assertEqual(customer_workspace(self.support,self.member.pk,self.studio.pk).relationship,"member")
        self.assertIsNone(customer_workspace(self.support,self.member.pk,self.studio2.pk))
        User.objects.filter(pk=self.member.pk).update(preferred_studio=self.studio2)
        self.assertIsNone(customer_workspace(self.support,self.member.pk,self.studio2.pk))
        StudioMembership.objects.filter(user=self.member).update(status=StudioMembership.Status.SUSPENDED)
        self.assertIsNone(customer_workspace(self.support,self.member.pk,self.studio.pk))

    def test_resource_requires_both_domains_and_owner(self):
        for cap in (Capability.AI_READ,Capability.STORAGE_READ,Capability.BILLING_READ):
            with self.assertRaises(PermissionDenied):
                customer_resource_workspace(self.support,self.owner.pk,self.studio.pk,capability=cap)
            self.assertIsNotNone(customer_resource_workspace(self.executive,self.owner.pk,self.studio.pk,capability=cap))
            self.assertIsNone(customer_resource_workspace(self.executive,self.member.pk,self.studio.pk,capability=cap))
            self.assertIsNone(customer_resource_workspace(self.executive,self.owner.pk,self.studio2.pk,capability=cap))
        with self.assertRaises(PermissionDenied):
            customer_resource_workspace(self.executive,self.owner.pk,self.studio.pk,capability=Capability.CUSTOMER_READ)

    def test_support_counts_and_projection(self):
        self.assertEqual(customer_support_summary(self.support,self.owner.pk)["open_count"],2)
        scoped=customer_support_summary(self.executive,self.owner.pk)
        self.assertEqual(scoped["open_count"],1)
        self.assertEqual(len(scoped["recent"]),1)
        self.assertNotIn("PRIVATE",repr(scoped))

    def test_audit_exact_scope_equivalent_and_projected(self):
        for actor in (self.support,self.executive,self.admin):
            expected=set(visible_audit_events(actor,InternalAuditEvent.objects.all()).filter(
                category="customer",action="internal.customer.view",target_type="accounts.User",
                target_id=str(self.owner.pk)).values_list("pk",flat=True))
            self.assertEqual(set(customer_view_events(actor,self.owner.pk).values_list("pk",flat=True)),expected)
            rows=customer_audit_history(actor,self.owner.pk)
            self.assertEqual({row["event_id"] for row in rows},expected)
            self.assertNotIn("PRIVATE",repr(rows))
        self.assertEqual({r["event_id"] for r in customer_audit_history(self.support,self.owner.pk)},{self.good.pk})
        self.assertEqual(len(customer_audit_history(self.admin,self.owner.pk,size=1)),1)
        with self.assertRaises(ValueError):
            customer_audit_history(self.admin,self.owner.pk,size=101)

    def _preflight(self, actor=None, target=None, **kw):
        args=dict(expected_status="active",desired_status="restricted",expected_is_active=True,reason="Synthetic review")
        args.update(kw)
        return lifecycle_request_preflight(actor or self.support,target or self.owner.pk,**args)

    def test_lifecycle_preflight_is_read_only(self):
        before=ApprovalRequest.objects.count()
        intent=self._preflight()
        self.assertEqual(intent.proposed_changes(),{"policy_version":1,"expected_status":"active",
            "desired_status":"restricted","expected_is_active":True})
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.account_status,"active")
        self.assertEqual(ApprovalRequest.objects.count(),before)

    def test_lifecycle_preflight_rejects_protected_stale_and_invalid(self):
        for target in (self.support.pk,self.executive.pk,self.admin.pk,self.bare.pk,uuid4()):
            with self.assertRaises(PermissionDenied):
                self._preflight(target=target)
        with self.assertRaises(PermissionDenied):
            self._preflight(actor=self.staff["finance"])
        for kw in ({"desired_status":"scheduled_for_deletion"},{"expected_status":"restricted","desired_status":"active"},
                   {"expected_is_active":False},{"reason":" "},{"expected_is_active":1}):
            with self.assertRaises(ValueError):
                self._preflight(**kw)

    def _reviewed(self):
        intent=self._preflight()
        a=ApprovalRequest.objects.create(kind=ApprovalRequest.Kind.ACCOUNT_RESTRICTION,
            risk_level=ApprovalRequest.Risk.HIGH,status=ApprovalRequest.Status.APPROVED,
            title="Synthetic review",reason=intent.reason,target_type="accounts.User",target_id=str(self.owner.pk),
            proposed_changes=intent.proposed_changes(),requester_user=self.support,requester=self.support.employee_profile,
            approver_department=self.exec_profile.department,reviewed_by_user=self.executive,
            reviewed_by=self.exec_profile,reviewed_at=timezone.now())
        InternalAuditEvent.objects.create(category="security",action="approval.request.approved",
            target_type="approval_request",target_id=a.reference,summary="Approved",
            metadata={"reviewer_user_id":str(self.executive.pk),"request_digest":request_digest(a),
                      "reviewed_at":a.reviewed_at.isoformat()})
        return a

    def test_review_preflight_requires_distinct_authorized_actors_and_evidence(self):
        a=self._reviewed()
        self.assertEqual(lifecycle_review_preflight(self.admin,a.pk).user_id,self.owner.pk)
        for actor in (self.support,self.executive,self.staff["finance"]):
            with self.assertRaises(PermissionDenied):
                lifecycle_review_preflight(actor,a.pk)
        a.refresh_from_db()
        self.assertEqual(a.status,ApprovalRequest.Status.APPROVED)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.account_status,"active")
        a.reason="tampered"
        a.save(update_fields=["reason"])
        with self.assertRaises(PermissionDenied):
            lifecycle_review_preflight(self.admin,a.pk)

    def test_review_preflight_rechecks_state_and_reviewer(self):
        a=self._reviewed()
        User.objects.filter(pk=self.owner.pk).update(account_status="restricted")
        with self.assertRaises(ValueError):
            lifecycle_review_preflight(self.admin,a.pk)
        User.objects.filter(pk=self.owner.pk).update(account_status="active")
        EmployeeProfile.objects.filter(pk=self.exec_profile.pk).update(status=EmployeeProfile.Status.SUSPENDED)
        with self.assertRaises(PermissionDenied):
            lifecycle_review_preflight(self.admin,a.pk)

    def test_customer_employee_overlap_is_protected_from_lifecycle(self):
        ClientProfile.objects.create(user=self.executive)
        self.assertIsNotNone(customer_profile(self.support,self.executive.pk))
        with self.assertRaises(PermissionDenied):
            self._preflight(target=self.executive.pk)

    def test_approval_linked_customer_audit_fails_closed_for_scoped_staff(self):
        for ref in (None, "unknown-reference", {"invalid": True}):
            InternalAuditEvent.objects.create(category="customer",action="internal.customer.view",
                target_type="accounts.User",target_id=str(self.owner.pk),summary="Hidden",
                metadata={"approval_reference":ref})
        visible=ApprovalRequest.objects.create(requester_user=self.support,
            requester=self.support.employee_profile,kind=ApprovalRequest.Kind.OTHER,
            title="Owned",reason="Synthetic")
        own=InternalAuditEvent.objects.create(category="customer",action="internal.customer.view",
            target_type="accounts.User",target_id=str(self.owner.pk),summary="Owned",
            metadata={"approval_reference":visible.reference})
        self.assertEqual(set(customer_view_events(self.support,self.owner.pk).values_list("pk",flat=True)),
                         {self.good.pk,own.pk})
        self.assertEqual(set(customer_view_events(self.support,self.owner.pk).values_list("pk",flat=True)),
            set(visible_audit_events(self.support,InternalAuditEvent.objects.all()).filter(
                category="customer",action="internal.customer.view",target_type="accounts.User",
                target_id=str(self.owner.pk)).values_list("pk",flat=True)))

    def test_explicit_executive_role_and_inconsistent_assignment(self):
        actor=self.staff["engineering"]
        role=actor.employee_profile.role
        InternalRole.objects.filter(pk=role.pk).update(is_executive=True)
        self.assertIn("security",customer_profile(actor,self.owner.pk))
        self.assertFalse(has_capability(User.objects.get(pk=actor.pk),Capability.CUSTOMER_LIFECYCLE_EXECUTE))
        EmployeeProfile.objects.filter(user=actor).update(department=self.exec_profile.department)
        with self.assertRaises(PermissionDenied):
            customer_profile(actor,self.owner.pk)

    def test_private_and_security_read_query_bound(self):
        for actor in (self.support,self.executive,self.admin):
            with self.assertNumQueries(2):
                customer_profile(actor,self.owner.pk)
            with self.assertNumQueries(3):
                customer_audit_history(actor,self.owner.pk)

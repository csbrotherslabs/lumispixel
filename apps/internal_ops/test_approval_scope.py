"""Approval scope is enforced in lists, detail, commands, and linked audits."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .approval_permissions import visible_approvals
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()


class ApprovalScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("customer-support", "finance", "engineering", "ai-operations", "executive", "marketing"):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW23B {code}", code=f"iw23b-{code}", department=department)
            user = User.objects.create_user(email=f"iw23b-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            profile = EmployeeProfile.objects.create(user=user, employee_id=f"IW23B-{code}",
                department=department, role=role, status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code] = user, profile
        cls.admin = User.objects.create_superuser(email="iw23b-admin@example.com", password="test-pass-123")
        requester, profile = cls.staff["customer-support"]
        cls.private = ApprovalRequest.objects.create(requester_user=requester, requester=profile,
            approver_department=cls.staff["finance"][1].department, kind=ApprovalRequest.Kind.OTHER,
            title="Confidential finance approval", reason="Confidential reason", risk_level=ApprovalRequest.Risk.HIGH)
        cls.own = ApprovalRequest.objects.create(requester_user=cls.staff["engineering"][0],
            requester=cls.staff["engineering"][1], kind=ApprovalRequest.Kind.OTHER, title="Engineering own approval",
            reason="Own reason")
        cls.credit = ApprovalRequest.objects.create(requester_user=requester, requester=profile,
            approver_department=cls.staff["finance"][1].department, kind=ApprovalRequest.Kind.AI_CREDITS,
            title="Scoped AI credit approval", reason="Credit reason", target_type="photographer_profile",
            target_id="1", proposed_changes={"purchased_units": 10})
        cls.audit = InternalAuditEvent.objects.create(category=InternalAuditEvent.Category.SECURITY,
            action="approval.request.create", target_type="approval_request", target_id=cls.private.reference,
            summary="Private approval audit marker", reason="Private approval audit reason")
        cls.domain_audit = InternalAuditEvent.objects.create(category=InternalAuditEvent.Category.AI,
            action="internal.ai.credit_grant.execute", target_type="photographer_profile", target_id="1",
            summary="Private credit audit marker", metadata={"approval_reference": cls.credit.reference})

    def login(self, code):
        self.client.force_login(self.staff[code][0])

    def test_queue_rows_search_and_counts_share_visibility(self):
        self.login("engineering")
        url = reverse("internal_ops:approvals")
        response = self.client.get(url)
        self.assertContains(response, self.own.reference)
        self.assertNotContains(response, self.private.reference)
        self.assertNotContains(response, self.credit.reference)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertEqual(response.context["high_risk_count"], 0)
        self.assertEqual(response.context["my_pending_count"], 1)
        response = self.client.get(url, {"q": self.private.reference})
        self.assertEqual(list(response.context["approvals"]), [])
        self.assertEqual(response.context["pending_count"], 1)

    def test_requester_routed_department_executive_and_admin_can_view(self):
        url = reverse("internal_ops:approval_detail", args=[self.private.reference])
        for code in ("customer-support", "finance", "executive"):
            with self.subTest(code=code):
                self.login(code)
                self.assertContains(self.client.get(url), self.private.title)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url), self.private.title)

    def test_unrelated_detail_and_posts_are_concealed(self):
        self.login("engineering")
        before = InternalAuditEvent.objects.count()
        for ref in (self.private.reference, "APR-NOTFOUND"):
            url = reverse("internal_ops:approval_detail", args=[ref])
            self.assertEqual(self.client.get(url).status_code, 404)
            for action in ("approved", "rejected", "cancel", "executed"):
                self.assertEqual(self.client.post(url, {"action": action, "note": "Denied"}).status_code, 404)
        self.private.refresh_from_db()
        self.assertEqual(self.private.status, ApprovalRequest.Status.PENDING)
        self.assertEqual(InternalAuditEvent.objects.count(), before)

    def test_domain_visibility_does_not_grant_review_or_unrelated_records(self):
        self.login("ai-operations")
        self.assertNotContains(self.client.get(reverse("internal_ops:approvals")), self.private.reference)
        response = self.client.get(reverse("internal_ops:approval_detail", args=[self.credit.reference]))
        self.assertContains(response, self.credit.title)
        self.assertFalse(response.context["can_review"])
        response = self.client.post(reverse("internal_ops:approval_detail", args=[self.credit.reference]),
            {"action": "approved", "note": "Denied"})
        self.assertEqual(response.status_code, 302)
        self.credit.refresh_from_db()
        self.assertEqual(self.credit.status, ApprovalRequest.Status.PENDING)

    def test_approval_linked_audits_hidden_across_surfaces(self):
        self.login("engineering")
        for route in ("dashboard", "audit"):
            response = self.client.get(reverse(f"internal_ops:{route}"))
            for event in (self.audit, self.domain_audit):
                self.assertNotContains(response, event.summary)
        self.assertEqual(self.client.get(reverse("internal_ops:audit")).context["approval_count"], 0)
        for event in (self.audit, self.domain_audit):
            self.assertEqual(self.client.get(reverse("internal_ops:audit_detail", args=[event.pk])).status_code, 404)
            self.assertEqual(self.client.post(reverse("internal_ops:audit_export"), {"reason": "Denied"}).status_code, 403)
        self.login("finance")
        for event in (self.audit, self.domain_audit):
            response = self.client.get(reverse("internal_ops:audit_detail", args=[event.pk]))
            self.assertContains(response, event.action)
            self.assertNotContains(response, event.summary)

    def test_legacy_requester_and_revocation(self):
        user, profile = self.staff["engineering"]
        legacy = ApprovalRequest.objects.create(requester=profile, kind=ApprovalRequest.Kind.OTHER,
            title="Legacy own request", reason="Legacy")
        conflict = ApprovalRequest.objects.create(requester=profile, requester_user=self.staff["marketing"][0],
            kind=ApprovalRequest.Kind.OTHER, title="Conflicting requester", reason="Conflict")
        self.assertTrue(visible_approvals(user).filter(pk=legacy.pk).exists())
        self.assertFalse(visible_approvals(user).filter(pk=conflict.pk).exists())
        self.login("engineering")
        InternalRole.objects.filter(pk=profile.role_id).update(is_active=False)
        self.assertEqual(self.client.get(reverse("internal_ops:approvals")).status_code, 403)

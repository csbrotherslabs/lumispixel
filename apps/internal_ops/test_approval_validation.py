from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import PhotographerProfile
from .governance import create_approval, decide_approval, cancel_approval
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole, InternalAuditEvent

User = get_user_model()


class ApprovalValidationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("ai-operations", "finance", "engineering", "customer-support"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW25 {code}", code=f"iw25-{code}", department=dept)
            user = User.objects.create_user(email=f"iw25-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            cls.staff[code] = EmployeeProfile.objects.create(user=user, department=dept, role=role,
                employee_id=f"IW25-{code}", status=EmployeeProfile.Status.ACTIVE)
        customer = User.objects.create_user(email="iw25-studio@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.photographer = PhotographerProfile.objects.create(user=customer, display_name="Studio",
            business_name="Studio", slug="iw25-studio")
        cls.customer = customer

    def create(self, **overrides):
        actor = self.staff["ai-operations"]
        params = dict(requester_user=actor.user, requester_employee=actor, kind=ApprovalRequest.Kind.AI_CREDITS,
            risk_level=ApprovalRequest.Risk.MEDIUM, title="Grant credits", reason="Test",
            target_type="photographer_profile", target_id=str(self.photographer.pk),
            proposed_changes={"purchased_units": 100}, approver_department=self.staff["finance"].department)
        params.update(overrides)
        return create_approval(**params)

    def test_creation_denies_unrelated_and_nonemployee_direct_callers(self):
        actor = self.staff["engineering"]
        for user, employee in ((actor.user, actor), (self.customer, None)):
            with self.assertRaises(PermissionError):
                self.create(requester_user=user, requester_employee=employee)
        self.assertFalse(ApprovalRequest.objects.exists())

    def test_resource_schema_routing_and_minimum_risk_enforced(self):
        for changes in ({"purchased_units": True}, {"purchased_units": 100, "extra": 1},
                        {"purchased_units": 10000}, {"purchased_units": -1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.create(proposed_changes=changes)
        for overrides in ({"approver_department": self.staff["engineering"].department},
                          {"approver_department": None}, {"target_type": "accounts.User"},
                          {"target_id": "invalid-id"}, {"risk_level": ApprovalRequest.Risk.LOW}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.create(**overrides)
        self.assertFalse(ApprovalRequest.objects.exists())
        self.assertFalse(InternalAuditEvent.objects.filter(action="approval.request.create").exists())

    def test_generic_form_cannot_submit_typed_resource_request(self):
        actor = self.staff["ai-operations"]
        self.client.force_login(actor.user)
        url = reverse("internal_ops:approval_create")
        response = self.client.post(url, {"kind": ApprovalRequest.Kind.AI_CREDITS,
            "risk_level": ApprovalRequest.Risk.HIGH, "title": "Bypass", "reason": "Test",
            "target_type": "photographer_profile", "target_id": str(self.photographer.pk),
            "approver_department": self.staff["finance"].department_id,
            "proposed_changes": '{"purchased_units": 100}'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ApprovalRequest.objects.exists())

    def test_revoked_reviewer_cannot_use_stale_service_identity(self):
        approval = self.create()
        reviewer = self.staff["finance"]
        InternalRole.objects.filter(pk=reviewer.role_id).update(is_active=False)
        with self.assertRaises(PermissionError):
            decide_approval(approval=approval, reviewer_user=reviewer.user, reviewer_employee=reviewer,
                decision=ApprovalRequest.Status.APPROVED, note="Denied")
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)

    def test_revoked_requester_cannot_cancel_using_stale_identity(self):
        approval = self.create()
        requester = self.staff["ai-operations"]
        InternalRole.objects.filter(pk=requester.role_id).update(is_active=False)
        with self.assertRaises(PermissionError):
            cancel_approval(approval=approval, requester_user=requester.user, requester_employee=requester,
                reason="Denied")
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)

    def test_sensitive_review_only_kind_requires_high_risk_and_executive_routing(self):
        for risk, dept in ((ApprovalRequest.Risk.LOW, None),
                           (ApprovalRequest.Risk.HIGH, self.staff["engineering"].department)):
            with self.assertRaises(ValueError):
                self.create(kind=ApprovalRequest.Kind.EMPLOYEE_ACCESS, risk_level=risk,
                            approver_department=dept, proposed_changes={})
        approval = self.create(kind=ApprovalRequest.Kind.EMPLOYEE_ACCESS,
            risk_level=ApprovalRequest.Risk.HIGH, approver_department=None, proposed_changes={})
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)

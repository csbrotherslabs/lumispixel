from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import PhotographerProfile
from apps.billing.models import AIUsageAccount, AIUsageTransaction, Plan, Subscription

from .governance import decide_approval, mark_approval_executed
from .resource_operations import execute_ai_credit_grant, execute_plan_override
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole


User = get_user_model()


class InternalResourceOperationsTests(TestCase):
    def setUp(self):
        self.ai_department, _ = Department.objects.get_or_create(name="AI Operations", code="ai-operations")
        self.finance_department, _ = Department.objects.get_or_create(name="Finance", code="finance")
        self.ai_role = InternalRole.objects.create(name="AI Operator 8F", code="ai-operator-8f", department=self.ai_department)
        self.finance_role = InternalRole.objects.create(name="Finance Operator 8F", code="finance-operator-8f", department=self.finance_department)
        self.requester_user = User.objects.create_user(email="ai-ops-8f@lumispixel.com", password="test-pass-123", first_name="Ari", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.requester = EmployeeProfile.objects.create(user=self.requester_user, employee_id="LP-AI-8F", department=self.ai_department, role=self.ai_role, status=EmployeeProfile.Status.ACTIVE)
        self.finance_user = User.objects.create_user(email="finance-8f@lumispixel.com", password="test-pass-123", first_name="Fin", account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.finance = EmployeeProfile.objects.create(user=self.finance_user, employee_id="LP-FIN-8F", department=self.finance_department, role=self.finance_role, status=EmployeeProfile.Status.ACTIVE)
        self.customer_user = User.objects.create_user(email="studio-8f@example.com", password="test-pass-123", first_name="Morgan", primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.photographer = PhotographerProfile.objects.create(user=self.customer_user, display_name="Morgan Studio", business_name="Morgan Studio", slug="morgan-studio-8f")

    def test_internal_resource_dashboards_require_employee_access(self):
        self.client.force_login(self.customer_user)
        for name in ("internal_ops:ai_operations", "internal_ops:storage_operations", "internal_ops:billing_operations"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.client.force_login(self.requester_user)
        for name in ("internal_ops:ai_operations", "internal_ops:storage_operations"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(self.client.get(reverse("internal_ops:billing_operations")).status_code, 403)
        self.client.force_login(self.finance_user)
        for name in ("internal_ops:ai_operations", "internal_ops:billing_operations"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(self.client.get(reverse("internal_ops:storage_operations")).status_code, 403)

    def test_ai_credit_request_requires_approval_before_balance_changes(self):
        account, _ = AIUsageAccount.objects.get_or_create(photographer=self.photographer)
        self.assertEqual(account.purchased_balance, 0)
        self.client.force_login(self.requester_user)
        response = self.client.post(reverse("internal_ops:request_ai_credit_grant"), {
            "photographer": self.photographer.pk,
            "units": "2500",
            "reason": "Service recovery credit for a verified processing incident.",
        })
        approval = ApprovalRequest.objects.get(kind=ApprovalRequest.Kind.AI_CREDITS)
        self.assertRedirects(response, reverse("internal_ops:approval_detail", args=[approval.reference]))
        account.refresh_from_db()
        self.assertEqual(account.purchased_balance, 0)
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)
        self.assertEqual(approval.approver_department, self.finance_department)

    def test_approved_ai_credit_grant_executes_ledger_and_audit_atomically(self):
        approval = ApprovalRequest.objects.create(
            requester=self.requester,
            requester_user=self.requester_user,
            kind=ApprovalRequest.Kind.AI_CREDITS,
            risk_level=ApprovalRequest.Risk.MEDIUM,
            title="Grant recovery credits",
            reason="Verified support recovery.",
            target_type="photographer_profile",
            target_id=str(self.photographer.pk),
            proposed_changes={"purchased_units": 3000},
            approver_department=self.finance_department,
        )
        decide_approval(approval=approval, reviewer_user=self.finance_user, reviewer_employee=self.finance, decision=ApprovalRequest.Status.APPROVED, note="Approved after incident verification.")
        self.client.force_login(self.finance_user)
        response = self.client.post(reverse("internal_ops:approved_operation", args=[approval.reference]), {"note": "Executed approved service recovery grant."})
        self.assertEqual(response.status_code, 302)
        approval.refresh_from_db()
        account = AIUsageAccount.objects.get(photographer=self.photographer)
        self.assertEqual(approval.status, ApprovalRequest.Status.EXECUTED)
        self.assertEqual(account.purchased_balance, 3000)
        tx = AIUsageTransaction.objects.get(idempotency_key=f"approval:{approval.reference}:ai-credit-grant")
        self.assertEqual(tx.kind, AIUsageTransaction.Kind.PURCHASE_GRANT)
        self.assertEqual(tx.purchased_units, 3000)
        self.assertTrue(InternalAuditEvent.objects.filter(action="internal.ai.credit_grant.execute", target_id=str(self.photographer.pk)).exists())

    def test_requester_cannot_execute_own_approved_ai_grant(self):
        approval = ApprovalRequest.objects.create(
            requester=self.requester,
            requester_user=self.requester_user,
            kind=ApprovalRequest.Kind.AI_CREDITS,
            risk_level=ApprovalRequest.Risk.MEDIUM,
            status=ApprovalRequest.Status.APPROVED,
            title="Self execution blocked",
            reason="Control test",
            target_type="photographer_profile",
            target_id=str(self.photographer.pk),
            proposed_changes={"purchased_units": 100},
            approver_department=self.finance_department,
        )
        self.client.force_login(self.requester_user)
        response = self.client.post(reverse("internal_ops:approved_operation", args=[approval.reference]), {"note": "Attempt self execution"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(AIUsageTransaction.objects.filter(source_reference=approval.reference).exists())

    def test_approved_plan_override_changes_authoritative_subscription(self):
        target = Plan.objects.get(code="pro")
        current = Subscription.objects.get(photographer=self.photographer)
        self.assertNotEqual(current.plan, target)
        requester_admin = User.objects.create_superuser(email="plan-request-admin@example.com", password="test-pass-123")
        approval = ApprovalRequest.objects.create(
            requester_user=requester_admin,
            kind=ApprovalRequest.Kind.PLAN_OVERRIDE,
            risk_level=ApprovalRequest.Risk.HIGH,
            title="Managed Pro override",
            reason="Sales-assisted temporary plan assignment.",
            target_type="photographer_profile",
            target_id=str(self.photographer.pk),
            proposed_changes={"plan_code": target.code, "previous_plan_code": current.plan.code},
            approver_department=self.finance_department,
        )
        decide_approval(approval=approval, reviewer_user=self.finance_user, reviewer_employee=self.finance, decision=ApprovalRequest.Status.APPROVED, note="Approved managed override.")
        self.client.force_login(self.finance_user)
        self.client.post(reverse("internal_ops:approved_operation", args=[approval.reference]), {"note": "Executed managed override after approval."})
        approval.refresh_from_db()
        current.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.EXECUTED)
        self.assertEqual(current.plan.code, "pro")
        self.assertEqual(current.provider, Subscription.Provider.NONE)
        event = current.lifecycle_events.get(approval_reference=approval.reference)
        self.assertEqual(event.source, "approval")
        self.assertEqual(event.previous_state["plan"], "free")
        self.assertEqual(event.current_state["plan"], "pro")
        self.assertTrue(InternalAuditEvent.objects.filter(action="internal.billing.plan_override.execute", target_id=str(self.photographer.pk)).exists())



    def _approved_resource(self, kind=ApprovalRequest.Kind.AI_CREDITS, changes=None):
        if changes is None:
            changes = {"purchased_units": 100}
        requester_user, requester = self.requester_user, self.requester
        if kind == ApprovalRequest.Kind.PLAN_OVERRIDE:
            requester_user = User.objects.filter(email="plan-helper-admin@example.com").first() or User.objects.create_superuser(email="plan-helper-admin@example.com", password="test-pass-123")
            requester = None
        approval = ApprovalRequest.objects.create(
            requester=requester, requester_user=requester_user,
            kind=kind, risk_level=ApprovalRequest.Risk.HIGH, title="Execution security test",
            reason="Test", target_type="photographer_profile", target_id=str(self.photographer.pk),
            proposed_changes=changes, approver_department=self.finance_department,
        )
        return decide_approval(approval=approval, reviewer_user=self.finance_user,
            reviewer_employee=self.finance, decision=ApprovalRequest.Status.APPROVED, note="Reviewed")

    def _execute_credit(self, approval, **kwargs):
        params = dict(approval=approval, photographer=self.photographer, executor_user=self.finance_user,
                      executor_employee=self.finance, note="Execute")
        params.update(kwargs)
        return execute_ai_credit_grant(**params)

    def test_legacy_finalizer_cannot_forge_execution_evidence(self):
        approval = self._approved_resource()
        with self.assertRaises(PermissionError):
            mark_approval_executed(approval=approval, executor_user=self.finance_user,
                executor_employee=self.finance, execution_note="Fake", execution_metadata={"ai_transaction_id": 1})
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.APPROVED)
        self.assertFalse(AIUsageTransaction.objects.filter(source_reference=approval.reference).exists())

    def test_direct_executor_rechecks_revoked_actor_and_self_execution(self):
        approval = self._approved_resource()
        with self.assertRaises(PermissionError):
            self._execute_credit(approval, executor_user=self.requester_user, executor_employee=self.requester)
        InternalRole.objects.filter(pk=self.finance_role.pk).update(is_active=False)
        with self.assertRaises(PermissionError):
            self._execute_credit(approval)
        self.assertFalse(AIUsageTransaction.objects.filter(source_reference=approval.reference).exists())

    def test_invalid_amounts_and_missing_reviewer_cannot_execute(self):
        for amount in (True, 1.5, "100", 0, -1, 2**63):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                self._approved_resource(changes={"purchased_units": amount})
        approval = self._approved_resource()
        ApprovalRequest.objects.filter(pk=approval.pk).update(reviewed_by_user=None)
        with self.assertRaises(PermissionError):
            self._execute_credit(approval)
        self.assertFalse(AIUsageTransaction.objects.filter(kind=AIUsageTransaction.Kind.PURCHASE_GRANT).exists())

    def test_replay_cannot_grant_credits_twice(self):
        approval = self._approved_resource()
        tx = self._execute_credit(approval)
        with self.assertRaises(ValueError):
            self._execute_credit(approval)
        self.assertEqual(AIUsageTransaction.objects.filter(source_reference=approval.reference).count(), 1)
        self.assertEqual(AIUsageAccount.objects.get(photographer=self.photographer).purchased_balance, 100)
        event = InternalAuditEvent.objects.get(action="approval.request.executed", target_id=approval.reference)
        self.assertEqual(event.metadata["execution"]["ai_transaction_id"], tx.pk)

    def test_audit_failure_rolls_back_credit_grant_and_execution(self):
        from unittest.mock import patch
        approval = self._approved_resource()
        with patch("apps.internal_ops.resource_operations.record_audit", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(RuntimeError):
                self._execute_credit(approval)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.APPROVED)
        self.assertFalse(AIUsageTransaction.objects.filter(source_reference=approval.reference).exists())
        self.assertFalse(AIUsageAccount.objects.filter(photographer=self.photographer, purchased_balance__gt=0).exists())

    def test_stale_plan_or_provider_managed_subscription_cannot_be_overridden(self):
        subscription = Subscription.objects.get(photographer=self.photographer)
        for previous_code in ("not-current", subscription.plan.code):
            approval = self._approved_resource(ApprovalRequest.Kind.PLAN_OVERRIDE,
                {"plan_code": "pro", "previous_plan_code": previous_code})
            if previous_code == subscription.plan.code:
                Subscription.objects.filter(pk=subscription.pk).update(provider=Subscription.Provider.STRIPE,
                    provider_subscription_id="synthetic-provider-id")
            with self.assertRaises(ValueError):
                execute_plan_override(approval=approval, photographer=self.photographer,
                    executor_user=self.finance_user, executor_employee=self.finance, note="Execute")
            approval.refresh_from_db()
            self.assertEqual(approval.status, ApprovalRequest.Status.APPROVED)
        subscription.refresh_from_db()
        self.assertEqual(subscription.provider_subscription_id, "synthetic-provider-id")



    def test_post_review_payload_change_blocks_execution(self):
        approval = self._approved_resource()
        ApprovalRequest.objects.filter(pk=approval.pk).update(proposed_changes={"purchased_units": 200})
        with self.assertRaises(ValueError):
            self._execute_credit(approval)
        self.assertFalse(AIUsageTransaction.objects.filter(source_reference=approval.reference).exists())

    def test_forged_approved_status_without_review_evidence_cannot_execute(self):
        approval = self._approved_resource()
        InternalAuditEvent.objects.filter(action="approval.request.approved", target_id=approval.reference).delete()
        with self.assertRaises(ValueError):
            self._execute_credit(approval)
        self.assertFalse(AIUsageTransaction.objects.filter(source_reference=approval.reference).exists())

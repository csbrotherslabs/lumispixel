"""Explicit PostgreSQL acceptance gate, not part of ordinary discovery.

Run separately with config.settings_test. Real independent transactions use
only synthetic data and the local test database.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from apps.accounts.models import PhotographerProfile
from apps.billing.models import AIUsageAccount, AIUsageTransaction
from .governance import create_approval, decide_approval
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole
from .resource_operations import execute_ai_credit_grant

User = get_user_model()


class SecurityConcurrencyAcceptanceTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_two_concurrent_executors_commit_exactly_one_credit_grant(self):
        self.assertEqual(connection.vendor, "postgresql")
        self.assertIn(connection.settings_dict["HOST"], ("127.0.0.1", "localhost", "::1"))
        self.assertTrue(connection.settings_dict["NAME"].startswith("test_"))
        profiles = []
        for code in ("ai-operations", "finance"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW28 concurrency {code}",
                code=f"iw28-concurrent-{code}", department=dept)
            user = User.objects.create_user(email=f"iw28-concurrent-{code}@example.com",
                password="test-pass-123", account_status=User.AccountStatus.ACTIVE, email_verified=True)
            profiles.append(EmployeeProfile.objects.create(user=user, department=dept, role=role,
                employee_id=f"IW28-CON-{code}", status=EmployeeProfile.Status.ACTIVE))
        requester, reviewer = profiles
        customer = User.objects.create_user(email="iw28-concurrent-studio@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        photographer = PhotographerProfile.objects.create(user=customer, display_name="Concurrency Studio",
            slug="iw28-concurrent-studio")
        account, _ = AIUsageAccount.objects.get_or_create(photographer=photographer)
        approval = create_approval(requester_user=requester.user, requester_employee=requester,
            kind=ApprovalRequest.Kind.AI_CREDITS, risk_level=ApprovalRequest.Risk.MEDIUM,
            title="Concurrent grant acceptance", reason="Synthetic acceptance",
            target_type="photographer_profile", target_id=str(photographer.pk),
            proposed_changes={"purchased_units": 250}, approver_department=reviewer.department)
        approval = decide_approval(approval=approval, reviewer_user=reviewer.user, reviewer_employee=reviewer,
            decision=ApprovalRequest.Status.APPROVED, note="Independent review")
        reviewer_user_id = reviewer.user_id
        barrier = Barrier(2, timeout=15)

        def attempt():
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET lock_timeout = '10s'")
                    cursor.execute("SET statement_timeout = '20s'")
                local_approval = ApprovalRequest.objects.get(pk=approval.pk)
                local_photographer = PhotographerProfile.objects.get(pk=photographer.pk)
                local_reviewer = EmployeeProfile.objects.get(pk=reviewer.pk)
                local_user = User.objects.get(pk=reviewer_user_id)
                barrier.wait()
                try:
                    execute_ai_credit_grant(approval=local_approval, photographer=local_photographer,
                        executor_user=local_user, executor_employee=local_reviewer, note="Concurrent execution")
                    return "committed"
                except ValueError as exc:
                    if str(exc) != "This operation requires an approved request.":
                        raise
                    return "rejected"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            jobs = [executor.submit(attempt) for _ in range(2)]
            results = [job.result(timeout=45) for job in jobs]
        self.assertCountEqual(results, ["committed", "rejected"])
        account.refresh_from_db()
        approval.refresh_from_db()
        self.assertEqual(account.purchased_balance, 250)
        self.assertEqual(approval.status, ApprovalRequest.Status.EXECUTED)
        self.assertEqual(AIUsageTransaction.objects.filter(source_reference=approval.reference).count(), 1)
        self.assertEqual(InternalAuditEvent.objects.filter(action="approval.request.executed",
            target_id=approval.reference).count(), 1)
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.ai.credit_grant.execute",
            metadata__approval_reference=approval.reference).count(), 1)

"""Explicit PostgreSQL acceptance gate for the IW13 provisioning lock."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from .governance import decide_approval
from .iw13_models import RemediationAction
from .iw13_services import assign_case, open_case, request_remediation
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole

User = get_user_model()


class IW13ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql", "Run this gate with PostgreSQL.")
        self.admin = User.objects.create_superuser(email="race-admin@example.test")
        self.staff = []
        for i, code in enumerate(("trust-safety", "trust-safety", "executive")):
            dept, _ = Department.objects.get_or_create(code=code, defaults={"name": code})
            role = InternalRole.objects.create(name=f"Race {i}", code=f"iw13-race-{i}", department=dept)
            user = User.objects.create_user(email=f"race-{i}@example.test", email_verified=True,
                                            account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, department=dept, role=role,
                                           employee_id=f"RACE-{i}", status=EmployeeProfile.Status.ACTIVE)
            self.staff.append(user)
        self.investigator, self.other, self.executive = self.staff
        self.case = open_case(self.investigator, "security", "account")

    def compete(self, first, second):
        barrier = Barrier(2, timeout=15)

        def execute(operation):
            close_old_connections()
            try:
                barrier.wait()
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(execute, operation) for operation in (first, second)]
            return [task.result(timeout=30) for task in tasks]

    def request(self):
        user = User.objects.get(pk=self.investigator.pk)
        return request_remediation(user, "security", self.case.pk,
                                   kind="account_review", expected_revision=0).pk

    def test_duplicate_requests_serialize_to_single_bound_approval(self):
        results = self.compete(self.request, self.request)
        self.assertEqual(results[0], results[1])
        self.assertEqual(RemediationAction.objects.count(), 1)
        self.assertEqual(ApprovalRequest.objects.filter(kind=ApprovalRequest.Kind.IW13_REMEDIATION).count(), 1)

    def test_review_and_assignment_serialize(self):
        action = RemediationAction.objects.get(pk=self.request())

        def review():
            user = User.objects.get(pk=self.executive.pk)
            try:
                decide_approval(approval=ApprovalRequest.objects.get(pk=action.approval_id),
                                reviewer_user=user, reviewer_employee=user.employee_profile,
                                decision="approved", note="Scope reviewed.")
                return "approved"
            except PermissionError:
                return "denied"

        def reassign():
            return assign_case(User.objects.get(pk=self.admin.pk), "security", self.case.pk,
                               assignee_id=self.other.employee_profile.pk, expected_revision=0).revision

        review_result, revision = self.compete(review, reassign)
        self.assertEqual(revision, 1)
        action.approval.refresh_from_db()
        self.assertEqual(action.approval.status, "approved" if review_result == "approved" else "pending")
        self.assertEqual(action.case_revision, 0)
        self.case.refresh_from_db()
        self.assertEqual(self.case.revision, 1)

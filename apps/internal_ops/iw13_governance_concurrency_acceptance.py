"""Explicit PostgreSQL acceptance for privacy source and policy version races."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from .iw13_governance import configure_review, submit_privacy_request
from .iw13_models import PrivacyRequest
from .iw13_services import open_case
from .models import Department, SupportTicket

User = get_user_model()


class GovernanceConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql", "Run with PostgreSQL")
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        self.admin = User.objects.create_superuser(email="iw13d-race-admin@example.test")
        self.customer = User.objects.create_user(email="iw13d-race-customer@example.test",
            email_verified=True, account_status=User.AccountStatus.ACTIVE)
        self.ticket = SupportTicket.objects.create(requester=self.customer, category="account", subject="Test", description="Test")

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
            jobs = [pool.submit(execute, op) for op in (first, second)]
            return [job.result(timeout=30) for job in jobs]

    def test_duplicate_source_intake_serializes(self):
        def submit():
            return submit_privacy_request(User.objects.get(pk=self.customer.pk), kind="access", ticket_id=self.ticket.pk)
        first, second = self.compete(submit, submit)
        self.assertEqual(first, second)
        self.assertEqual(PrivacyRequest.objects.count(), 1)

    def test_policy_versions_serialize(self):
        rows = [open_case(self.admin, "compliance", "retention") for _ in range(2)]
        def configure(row):
            return configure_review(User.objects.get(pk=self.admin.pk), "compliance", row.pk,
                expected_revision=0, deadline_days=20, data_class="gallery", retention_days=30).policy_version
        actual = self.compete(lambda: configure(rows[0]), lambda: configure(rows[1]))
        self.assertEqual(sorted(actual), [1, 2])

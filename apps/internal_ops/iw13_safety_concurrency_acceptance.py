"""Explicit PostgreSQL-only concurrency acceptance for Batch C."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase

from .iw13_models import SafetyReferral, TrustSafetyCase
from .iw13_safety import promote_referral, refer_ticket
from .models import Department, EmployeeProfile, InternalRole, SupportTicket

User = get_user_model()


class SafetyConcurrencyTests(TransactionTestCase):
    def test_concurrent_referral_and_promotion_are_idempotent(self):
        self.assertEqual(connection.vendor, "postgresql", "Use PostgreSQL for this acceptance gate.")
        admin = User.objects.create_superuser(email="iw13c-concurrent@example.test")
        dept, _ = Department.objects.get_or_create(code="trust-safety", defaults={"name": "Trust & Safety"})
        role = InternalRole.objects.create(name="Investigator", code="iw13c-concurrent", department=dept)
        owner = User.objects.create_user(email="iw13c-owner@example.test", email_verified=True,
                                         account_status=User.AccountStatus.ACTIVE)
        EmployeeProfile.objects.create(user=owner, employee_id="IW13C-CONCURRENT", role=role,
                                       department=dept, status=EmployeeProfile.Status.ACTIVE)
        ticket = SupportTicket.objects.create(requester=admin, category="safety", subject="Report", description="Report")

        def compete(command):
            barrier = Barrier(2)
            def run():
                close_old_connections()
                try:
                    barrier.wait(timeout=10)
                    return command()
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(run) for _ in range(2)]
                return [future.result(timeout=30) for future in futures]

        compete(lambda: refer_ticket(admin, ticket.pk, kind="fraud"))
        referral = SafetyReferral.objects.get(ticket=ticket)
        results = compete(lambda: promote_referral(owner, referral.pk).pk)
        self.assertEqual(results[0], results[1])
        self.assertEqual(TrustSafetyCase.objects.count(), 1)

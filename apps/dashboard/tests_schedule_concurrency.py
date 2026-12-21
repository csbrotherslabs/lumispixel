"""Real PostgreSQL transaction tests for empty-slot and shared-person races."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.billing.models import Plan
from apps.clients.models import Client, ClientSession
from .models import StudioMembership
from .schedule_mutations import require_available


@skipUnlessDBFeature("has_select_for_update")
class ScheduleConcurrencyTests(TransactionTestCase):
    def setUp(self):
        super().setUp()
        # TransactionTestCase flushes migration-seeded catalog rows. Provision
        # the minimum billing prerequisite for real profile/subscription creation
        # on every test, independent of suite order.
        Plan.objects.update_or_create(code="free", defaults={
            "name": "Free", "is_active": True, "customer_selectable": True,
        })

    def studio(self, code):
        owner = User.objects.create_user(email=code+"@example.test", email_verified=True,
            account_status=User.AccountStatus.ACTIVE)
        studio = PhotographerProfile.objects.create(user=owner, business_name=code, onboarding_completed=True)
        client = Client.objects.create(photographer=studio, first_name=code)
        return studio, client

    def race(self, targets):
        barrier = Barrier(2, timeout=10)
        starts = (timezone.now()+timedelta(days=4)).replace(second=0, microsecond=0)
        def reserve(target):
            close_old_connections()
            studio_id, client_id, member_ids = target
            try:
                barrier.wait()
                with transaction.atomic():
                    if connection.vendor == "postgresql":
                        with connection.cursor() as cursor:
                            cursor.execute("SET LOCAL lock_timeout = '10s'")
                    studio = PhotographerProfile.objects.get(pk=studio_id)
                    try:
                        require_available(studio, starts, 60, member_ids=member_ids)
                    except ValidationError as exc:
                        if exc.messages != ["The selected time is unavailable. Choose another time."]:
                            raise
                        return False
                    row = ClientSession.objects.create(photographer=studio, client_id=client_id,
                        starts_at=starts, duration_minutes=60, session_type="Portrait")
                    row.assigned_members.set(member_ids)
                return True
            finally:
                connections["default"].close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve, target) for target in targets]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(ClientSession.objects.count(), 1)

    def test_same_studio_empty_slot_serializes(self):
        studio, client = self.studio("race-a")
        self.race([(studio.pk, client.pk, []), (studio.pk, client.pk, [])])

    def test_two_studios_cannot_double_book_shared_person(self):
        first, first_client = self.studio("race-first")
        second, second_client = self.studio("race-second")
        person = User.objects.create_user(email="shared-race@example.test", email_verified=True,
            account_status=User.AccountStatus.ACTIVE)
        members = [StudioMembership.objects.create(studio=studio, user=person,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.PHOTOGRAPHER)
            for studio in (first, second)]
        self.race([(first.pk, first_client.pk, [members[0].pk]),
                   (second.pk, second_client.pk, [members[1].pk])])

"""Opt-in IW6.3 identity-only PostgreSQL scale acceptance (not HTTP benchmark)."""
import os
from statistics import mean
from time import perf_counter

from django.db import connection
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.dashboard.models import StudioMembership
from .customer_identity import (IdentityFilter, identity_page, identity_by_email, identity_for,
                                population_counts, membership_diagnostics)
from .iw3_fixtures import assert_test_database
from .iw6_baseline_acceptance import CustomerSQL, emit, percentile


class IdentityScaleAcceptance(TestCase):
    def test_identity_scale(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        mode = os.getenv("IW63_SCALE","moderate")
        self.assertIn(mode,("moderate","enterprise","extended"))
        legacy, owners, members = {"moderate":(10000,1000,100),
            "enterprise":(100000,10000,1000),"extended":(1000000,100000,10000)}[mode]
        samples = int(os.getenv("IW63_SAMPLES","30"))
        self.assertTrue(10<=samples<=100)
        admin = User.objects.create_superuser(email="iw63-scale-admin@example.invalid",password="test")
        joined = timezone.now()
        # Interleaved profile kinds and tied timestamps, plus membership-only accounts.
        stride = legacy//owners
        for start in range(0,legacy,1000):
            users = User.objects.bulk_create([User(email=f"iw63-scale-{i}@example.invalid",password="!",
                date_joined=joined) for i in range(start,min(start+1000,legacy))],batch_size=1000)
            owner_rows, client_rows = [], []
            for i,u in enumerate(users,start):
                if i%stride==0:
                    owner_rows.append(PhotographerProfile(user=u,slug=f"iw63-scale-{i}"))
                    if i%100==0:
                        client_rows.append(ClientProfile(user=u))
                else:
                    client_rows.append(ClientProfile(user=u))
            PhotographerProfile.objects.bulk_create(owner_rows,batch_size=1000)
            ClientProfile.objects.bulk_create(client_rows,batch_size=1000)
        studios = list(PhotographerProfile.objects.order_by("pk").values_list("pk",flat=True)[:2])
        for start in range(0,members,1000):
            users = User.objects.bulk_create([User(email=f"iw63-member-{i}@example.invalid",password="!",
                date_joined=joined) for i in range(start,min(start+1000,members))],batch_size=1000)
            StudioMembership.objects.bulk_create([StudioMembership(user=u,studio_id=studio,
                status=StudioMembership.Status.ACTIVE) for u in users for studio in studios],batch_size=1000)
        # Refresh planner statistics on the isolated test database only.
        with connection.cursor() as cursor:
            for table in (User,ClientProfile,PhotographerProfile,StudioMembership):
                cursor.execute("ANALYZE "+connection.ops.quote_name(table._meta.db_table))
        counts = population_counts(admin)
        self.assertEqual(counts["legacy"],legacy)
        self.assertEqual(counts["operational"],legacy+members)
        self.assertEqual(counts["photographer_profiles"],owners)
        self.assertEqual(counts["membership_only"],members)
        self.assertEqual(counts["dual_profile"],legacy//100)
        self.assertEqual(membership_diagnostics(admin)["qualifying_rows"],2*members)
        emit("IDENTITY_SCALE",mode=mode,legacy=legacy,owners=owners,members=members,counts=counts)
        first = identity_page(admin,kind=IdentityFilter.PHOTOGRAPHER)
        self.assertEqual(len(first.rows),50)
        self.assertIsNotNone(first.next_cursor)
        target = User.objects.get(email="iw63-scale-0@example.invalid")
        scenarios = (
            ("all",lambda:identity_page(admin),5),
            ("photographer",lambda:identity_page(admin,kind=IdentityFilter.PHOTOGRAPHER),3),
            ("photographer_next",lambda:identity_page(admin,kind=IdentityFilter.PHOTOGRAPHER,after=first.next_cursor),3),
            ("membership_only",lambda:identity_page(admin,kind=IdentityFilter.MEMBERSHIP_ONLY),3),
            ("exact_email",lambda:identity_by_email(admin,target.email),2),
            ("exact_uuid",lambda:identity_for(admin,target.pk),2),
        )
        strict = os.getenv("IW63_STRICT_LATENCY")=="1"
        for label,call,budget in scenarios:
            times,queries=[],[]
            for _ in range(samples):
                probe=CustomerSQL()
                start=perf_counter()
                with connection.execute_wrapper(probe):
                    result=call()
                times.append((perf_counter()-start)*1000)
                queries.append(len(probe.rows))
                if hasattr(result,"rows"):
                    self.assertEqual(len(result.rows),50)
                    self.assertEqual(len({r.user_id for r in result.rows}),50)
                    if label=="photographer_next":
                        self.assertFalse({r.user_id for r in result.rows}&{r.user_id for r in first.rows})
                else:
                    self.assertEqual(result.user_id,target.pk)
            self.assertLessEqual(max(queries),budget)
            p95=percentile(times,.95)
            met=mean(times)<=250 and p95<=400
            emit("IDENTITY_BENCH",mode=mode,route=label,samples=samples,
                 mean_ms=round(mean(times),3),p95_ms=round(p95,3),queries_max=max(queries),target_met=met)
            if os.getenv("IW63_EXPLAIN")=="1":
                for plan in probe.safe_plans():
                    emit("IDENTITY_PLAN",mode=mode,route=label,**plan)
            if strict:
                self.assertTrue(met,label)

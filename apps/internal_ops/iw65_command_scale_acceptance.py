"""Opt-in local PostgreSQL HTTP benchmark; refresh measured separately."""
import os
from statistics import mean
from time import perf_counter
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import User
from .customer_command import refresh_customer_command,command_snapshot
from .iw3_fixtures import assert_test_database
from .iw6_concurrency_acceptance import seed_population
from .iw6_baseline_acceptance import CustomerSQL,emit,percentile


class CustomerCommandScaleAcceptance(TestCase):
    def test_command_center_scale(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        mode=os.getenv("IW6_SCALE","moderate")
        self.assertIn(mode,("moderate","enterprise"))
        samples=int(os.getenv("IW65_SAMPLES","30"))
        self.assertTrue(10<=samples<=100)
        owner,target,staff=seed_population()
        admin=User.objects.create_superuser(email="iw65-scale-admin@example.invalid",password="test")
        # The established fixture is profile-based. Add membership-only and dual
        # relationships explicitly to exercise the expanded population.
        from apps.accounts.models import ClientProfile,PhotographerProfile
        from apps.dashboard.models import StudioMembership
        studios=list(PhotographerProfile.objects.order_by("pk").values_list("pk",flat=True)[:2])
        member_count=100 if mode=="moderate" else 1000
        users=User.objects.bulk_create([User(email=f"iw65-scale-member-{i}@example.invalid",password="!")
            for i in range(member_count)],batch_size=1000)
        StudioMembership.objects.bulk_create([StudioMembership(user=u,studio_id=studio,
            status=StudioMembership.Status.ACTIVE) for u in users for studio in studios],batch_size=1000)
        ClientProfile.objects.get_or_create(user=owner)
        started=perf_counter()
        with connection.execute_wrapper(CustomerSQL()) as unused:
            refresh_customer_command()
        refresh_ms=(perf_counter()-started)*1000
        report=command_snapshot(admin)
        counts={k:v["value"] for k,v in report["metrics"].items()}
        self.assertEqual(counts["legacy"],10000 if mode=="moderate" else 100000)
        self.assertEqual(counts["operational"],counts["legacy"]+member_count)
        self.assertEqual(counts["membership_only"],member_count)
        self.assertEqual(counts["dual_profile"],1)
        emit("COMMAND_REFRESH",mode=mode,elapsed_ms=round(refresh_ms,3),counts=counts)
        url=reverse("internal_ops:customer_command")
        cohort=reverse("internal_ops:customer_cohort")
        for actor,label in ((staff["support"].user,"support"),(staff["executive"].user,"executive"),(admin,"superuser")):
            self.client.force_login(actor)
            for days in (7,30,90):
                times,queries=[],[]
                for _ in range(samples):
                    probe=CustomerSQL()
                    start=perf_counter()
                    with connection.execute_wrapper(probe):
                        response=self.client.get(url,{"days":days})
                    times.append((perf_counter()-start)*1000)
                    queries.append(len(probe.rows))
                    self.assertEqual(response.status_code,200)
                    self.assertEqual(response.context["status"],"measured")
                    self.assertEqual(len(response.context["trend"]),days)
                    self.assertEqual(response.context["headline"][0]["value"],counts["operational"])
                self.assertLessEqual(max(queries),12)
                p95=percentile(times,.95)
                met=mean(times)<=250 and p95<=400
                emit("COMMAND_BENCH",mode=mode,actor=label,days=days,samples=samples,
                     mean_ms=round(mean(times),3),p95_ms=round(p95,3),queries_max=max(queries),target_met=met)
                if os.getenv("IW65_STRICT_LATENCY")=="1":
                    self.assertTrue(met,label)
            for key in ("operational","photographer_profiles","membership_only"):
                response=self.client.get(cohort,{"metric":key})
                self.assertEqual(response.status_code,200)
                self.assertEqual(len(response.context["rows"]),50)
        self.client.force_login(staff["finance"].user)
        self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.get(cohort).status_code,403)

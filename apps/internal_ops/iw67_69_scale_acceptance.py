"""Local synthetic PostgreSQL acceptance for both 360 views and photographer directory."""
import os
from statistics import mean
from datetime import timedelta
from django.utils import timezone
from time import perf_counter
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import User, ClientProfile
from apps.dashboard.models import StudioMembership
from .customer_command import refresh_customer_command,utc_day
from .customer_segments import refresh_customer_segments
from .models import CustomerOperationalNote
from .iw6_concurrency_acceptance import seed_population
from .iw6_baseline_acceptance import CustomerSQL,emit,percentile

class IntegratedOperationsScale(TestCase):
    def test_operations_at_scale(self):
        owner,target,staff=seed_population()
        studio=owner.photographer_profile
        ClientProfile.objects.create(user=owner)
        member=User.objects.create_user(email="iw679-scale-member@example.invalid",password="test")
        StudioMembership.objects.create(user=member,studio=studio,status="active")
        admin=User.objects.create_superuser(email="iw679-scale-admin@example.invalid",password="test")
        # Populate nonempty older onboarding cohorts and note history.
        older=list(User.objects.filter(client_profile__isnull=False).order_by("pk").values_list("pk",flat=True)[:1000])
        User.objects.filter(pk__in=older).update(date_joined=timezone.now()-timedelta(days=15),onboarding_completed=False)
        CustomerOperationalNote.objects.bulk_create([CustomerOperationalNote(customer=target,author=admin,body="Synthetic note") for _ in range(30)])
        refresh_customer_command()
        refresh_customer_segments()
        day=utc_day(timezone.now()).isoformat()
        samples=int(os.getenv("IW679_SAMPLES","20"))
        self.assertTrue(5<=samples<=50)
        misses=[]
        for label,actor in (("support",staff["support"].user),("executive",staff["executive"].user),("admin",admin)):
            self.client.force_login(actor)
            for scenario,url,budget in (("client",reverse("internal_ops:customer_detail",args=[target.pk]),15),
                ("dual_heavy",reverse("internal_ops:customer_detail",args=[owner.pk]),15),
                ("member",reverse("internal_ops:customer_detail",args=[member.pk]),15),
                ("workspace",reverse("internal_ops:photographer_detail",args=[studio.pk]),15),
                ("photographers",reverse("internal_ops:photographer_list"),12),
                ("segments",reverse("internal_ops:customer_segments"),10),
                ("segment_cohort",reverse("internal_ops:customer_segment_detail",args=["onboarding_7d"])+"?as_of="+day,12),
                ("notes",reverse("internal_ops:customer_notes",args=[target.pk]),12)):
                timings,counts=[],[]
                for _ in range(samples):
                    probe=CustomerSQL()
                    start=perf_counter()
                    with connection.execute_wrapper(probe):
                        response=self.client.get(url)
                    timings.append((perf_counter()-start)*1000)
                    counts.append(len(probe.rows))
                    self.assertEqual(response.status_code,200)
                    if scenario=="segment_cohort":
                        self.assertEqual(len(response.context["rows"]),50)
                    if scenario=="notes":
                        self.assertEqual(len(response.context["notes"]),25)
                    if scenario=="member" or label=="support" and scenario in ("workspace","dual_heavy"):
                        self.assertEqual(response.context["resources"],{})
                avg,p95=mean(timings),percentile(timings,.95)
                met=avg<=250 and p95<=400 and max(counts)<=budget
                emit("OPERATIONS360_BENCH",actor=label,scenario=scenario,mean_ms=round(avg,3),
                    p95_ms=round(p95,3),queries_max=max(counts),samples=samples,target_met=met)
                if not met: misses.append((label,scenario))
                if os.getenv("IW679_EXPLAIN")=="1" and label=="admin":
                    for plan in probe.safe_plans(): emit("OPERATIONS360_PLAN",scenario=scenario,**plan)
        self.assertFalse(misses,misses)

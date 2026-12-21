"""Explicit local PostgreSQL benchmark; sanitized plans and strict optional latency."""
import os
from statistics import mean, median
from time import perf_counter

from django.db import connection, transaction
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.dashboard.models import StudioMembership
from .customer_command import refresh_customer_command
from .iw3_fixtures import assert_test_database
from .iw6_concurrency_acceptance import seed_population
from .iw6_baseline_acceptance import CustomerSQL, emit, percentile


class DirectoryScaleAcceptance(TestCase):
    def test_directory_at_scale(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        mode=os.getenv("IW6_SCALE","moderate")
        self.assertIn(mode,("moderate","enterprise"))
        samples=int(os.getenv("IW66_SAMPLES","20"))
        self.assertTrue(5<=samples<=50)
        owner,target,staff=seed_population()
        admin=User.objects.create_superuser(email="iw66-scale-admin@example.invalid",password="test")
        member_count=100 if mode=="moderate" else 1000
        studios=list(PhotographerProfile.objects.order_by("pk").values_list("pk",flat=True)[:2])
        members=User.objects.bulk_create([User(email=f"iw66-scale-member-{i}@example.invalid",password="!")
            for i in range(member_count)],batch_size=1000)
        StudioMembership.objects.bulk_create([StudioMembership(user=u,studio_id=s,status=StudioMembership.Status.ACTIVE)
            for u in members for s in studios],batch_size=1000)
        ClientProfile.objects.create(user=owner)
        User.objects.filter(pk=target.pk).update(first_name="RareNeedle",last_name="Northstar",
            account_status=User.AccountStatus.RESTRICTED)
        PhotographerProfile.objects.filter(user=owner).update(business_name="RareBrand Studio",
            business_type=PhotographerProfile.BusinessType.STUDIO)
        refresh_customer_command()
        with connection.cursor() as cursor:
            for table in ("accounts_user","accounts_clientprofile","accounts_photographerprofile",
                          "dashboard_studiomembership"):
                cursor.execute(f"ANALYZE {table}")
            cursor.execute("SELECT indexrelid::regclass::text, indisvalid FROM pg_index "
                           "WHERE indexrelid::regclass::text LIKE 'iw66_%_trgm' OR "
                           "indexrelid=to_regclass('iw66_user_status_recent_idx')")
            indexes=cursor.fetchall()
        self.assertEqual({name for name,_ in indexes},{
            "iw66_user_email_trgm", "iw66_user_first_nonempty_trgm",
            "iw66_user_last_nonempty_trgm", "iw66_client_name_nonempty_trgm",
            "iw66_photo_name_nonempty_trgm", "iw66_photo_business_nonempty_trgm",
            "iw66_user_status_recent_idx"})
        self.assertTrue(all(valid for _,valid in indexes))
        emit("DIRECTORY_INDEXES",mode=mode,indexes=[name for name,_ in indexes])
        with connection.cursor() as cursor:
            settings = ("server_version_num", "jit", "jit_above_cost", "jit_inline_above_cost",
                        "jit_optimize_above_cost", "max_parallel_workers_per_gather",
                        "parallel_setup_cost", "parallel_tuple_cost", "work_mem")
            cursor.execute("SELECT name, setting FROM pg_settings WHERE name = ANY(%s)", [list(settings)])
            emit("DIRECTORY_PLANNER_SETTINGS", mode=mode, settings=dict(cursor.fetchall()))
        from .iw653_index_acceptance import report_gin_indexes
        report_gin_indexes("strict_fresh", mode)
        # Local benchmark only, after fixture generation. Fail fast on runaway
        # SQL (including EXPLAIN), rather than repeat a multi-minute request.
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = '5000ms'")
        legacy=reverse("internal_ops:customers")
        operational=reverse("internal_ops:customer_cohort")
        expected=10100 if mode=="moderate" else 101000
        misses=[]
        for label,actor in (("support",staff["support"].user),("executive",staff["executive"].user),("superuser",admin)):
            self.client.force_login(actor)
            first=self.client.get(operational)
            self.assertEqual(first.context["customer_count"],expected)
            self.assertEqual(len(first.context["rows"]),50)
            seen={r["pk"] for r in first.context["rows"]}
            page=first
            for _ in range(19):
                deep_url=page.context["navigation"]["next_url"]
                self.assertTrue(deep_url)
                page=self.client.get(operational+deep_url)
                self.assertEqual(page.status_code,200)
                ids={r["pk"] for r in page.context["rows"]}
                self.assertFalse(ids & seen)
                seen.update(ids)
            self.assertEqual(len(seen),1000)
            cases=[
                ("legacy_directory",legacy,{},None),
                ("legacy_email",legacy,{"q":target.email},{target.pk}),
                ("legacy_business",legacy,{"q":"Synthetic studio"},None),
                ("legacy_type",legacy,{"type":"photographer"},None),
                ("directory",operational,{},None),
                ("email",operational,{"q":target.email.upper()},{target.pk}),
                ("uuid",operational,{"q":str(target.pk)},{target.pk}),
                ("name",operational,{"q":"RareNeedle"},{target.pk}),
                ("rare_business",operational,{"q":"RareBrand"},{owner.pk}),
                ("common_business",operational,{"q":"Synthetic studio"},None),
                ("short_prefix",operational,{"q":"iw"},None),
                ("no_match",operational,{"q":"NoSuchNameZZZ"},set()),
                ("photographer",operational,{"type":"photographer"},None),
                ("membership_only",operational,{"type":"membership_only"},None),
                ("status",operational,{"status":"restricted"},{target.pk}),
                ("combined",operational,{"q":"RareBrand","workspace":"studio","type":"dual_profile"},{owner.pk}),
                ("oldest",operational,{"sort":"oldest"},None),
                ("deep_page",operational+deep_url,{},None),
                ("previous_page",operational+page.context["navigation"]["previous_url"],{},None),
            ]
            for name,url,params,wanted in cases:
                emit("DIRECTORY_START",mode=mode,actor=label,scenario=name)
                times,counts,sql_times,candidate_times,hydration_times=[],[],[],[],[]
                for _ in range(samples):
                    probe=CustomerSQL()
                    started=perf_counter()
                    with connection.execute_wrapper(probe):
                        response=self.client.get(url,params) if params else self.client.get(url)
                    times.append((perf_counter()-started)*1000)
                    counts.append(len(probe.rows))
                    sql_times.append(sum(ms for _,_,_,ms in probe.rows))
                    candidate_times.append(sum(ms for sql,_,_,ms in probe.rows
                                               if "directory_branch_" in sql or "directory_probe" in sql))
                    hydration_times.append(sum(ms for sql,_,_,ms in probe.rows
                                               if "directory_hydration" in sql))
                    self.assertEqual(response.status_code,200,(label,name))
                    ids=[r["pk"] for r in response.context["rows"]]
                    self.assertLessEqual(len(ids),50)
                    self.assertEqual(len(ids),len(set(ids)))
                    if wanted is not None:
                        self.assertEqual(set(ids),wanted,(label,name))
                    else:
                        self.assertEqual(len(ids),50,(label,name))
                    for sql,_,_,_ in probe.rows:
                        lower=sql.lower()
                        self.assertNotIn(" offset ",lower)
                        if "accounts_user" in lower and ("accounts_clientprofile" in lower or "accounts_photographerprofile" in lower):
                            self.assertNotIn("count(",lower)
                self.assertLessEqual(max(counts),10,(label,name))
                p95=percentile(times,.95)
                met=mean(times)<=250 and p95<=400
                emit("DIRECTORY_BENCH",mode=mode,actor=label,scenario=name,samples=samples,
                    mean_ms=round(mean(times),3),median_ms=round(median(times),3),p95_ms=round(p95,3),
                    queries_max=max(counts),target_met=met,
                    sql_execute_mean_ms=round(mean(sql_times),3),
                    sql_execute_p95_ms=round(percentile(sql_times,.95),3),
                    candidate_mean_ms=round(mean(candidate_times),3),
                    candidate_p95_ms=round(percentile(candidate_times,.95),3),
                    hydration_mean_ms=round(mean(hydration_times),3),
                    hydration_p95_ms=round(percentile(hydration_times,.95),3))
                if os.getenv("IW66_EXPLAIN")=="1" and label in ("support","superuser"):
                    for plan in probe.safe_plans():
                        emit("DIRECTORY_PLAN",mode=mode,scenario=name,**plan)
                if (os.getenv("IW66_PLAN_AB")=="1" and label=="support"
                        and name in ("legacy_directory","legacy_business","common_business")):
                    # Diagnostic runs only: exclude from timed samples and roll
                    # each SET LOCAL back to its savepoint. Production settings
                    # and the acceptance assertions remain unchanged.
                    for variant, statements in (
                        ("baseline", ()),
                        ("jit_off", ("SET LOCAL jit = off",)),
                        ("parallel_off", ("SET LOCAL max_parallel_workers_per_gather = 0",)),
                        ("both_off", ("SET LOCAL jit = off",
                                      "SET LOCAL max_parallel_workers_per_gather = 0")),
                    ):
                        with transaction.atomic():
                            with connection.cursor() as cursor:
                                for statement in statements:
                                    cursor.execute(statement)
                            for plan in probe.safe_plans(candidate_only=True):
                                emit("DIRECTORY_PLAN_AB",mode=mode,actor=label,scenario=name,
                                     variant=variant,**plan)
                            transaction.set_rollback(True)
                if not met:
                    misses.append((label,name,round(mean(times),3),round(p95,3)))
        for label in ("finance","engineering","marketing","ai","suspended"):
            self.client.force_login(staff[label].user)
            for url in (legacy,operational):
                self.assertEqual(self.client.get(url).status_code,403)
        self.client.force_login(staff["support"].user)
        self.assertEqual(self.client.get(operational,{"metric":"unverified"}).status_code,403)

        emit("DIRECTORY_SUMMARY",mode=mode,scenarios=57,latency_misses=misses)
        if os.getenv("IW66_STRICT_LATENCY")=="1":
            self.assertEqual(misses,[],"Directory latency budget misses")

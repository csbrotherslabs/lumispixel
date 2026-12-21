"""Synthetic-only GIN diagnostics and fresh/maintained/write-churn comparison.

Never installs extensions, changes production settings, or cleans indexes in
the strict directory benchmark. The optional pgstattuple function is observed
only if already installed and executable; otherwise report the limitation.
"""
import os
from statistics import mean
from time import perf_counter

from django.db import connection, transaction, DatabaseError
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import User, ClientProfile, PhotographerProfile
from .customer_command import refresh_customer_command
from .iw3_fixtures import assert_test_database
from .iw6_concurrency_acceptance import seed_population
from .iw6_baseline_acceptance import CustomerSQL, emit, percentile

GIN_NAMES = (
    "iw66_user_email_trgm", "iw66_user_first_nonempty_trgm",
    "iw66_user_last_nonempty_trgm", "iw66_client_name_nonempty_trgm",
    "iw66_photo_name_nonempty_trgm", "iw66_photo_business_nonempty_trgm",
)


def report_gin_indexes(stage, mode):
    assert_test_database()
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT c.relname, pg_relation_size(c.oid), c.reloptions, "
            "i.indisvalid, i.indisready, i.indpred IS NOT NULL "
            "FROM pg_class c JOIN pg_index i ON c.oid=i.indexrelid "
            "WHERE c.relname=ANY(%s) ORDER BY c.relname", [list(GIN_NAMES)])
        rows = cursor.fetchall()
        cursor.execute("SELECT to_regprocedure('pgstatginindex(regclass)') IS NOT NULL")
        installed = cursor.fetchone()[0]
    for name, size, options, valid, ready, partial in rows:
        pending = None
        status = "extension_unavailable"
        if installed:
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute("SELECT pending_pages,pending_tuples FROM pgstatginindex(%s::regclass)", [name])
                    pages, tuples = cursor.fetchone()
                    pending = {"pages":pages, "tuples":tuples}
                status = "measured"
            except DatabaseError:
                status = "not_accessible"
        emit("GIN_INDEX",mode=mode,stage=stage,index=name,size_bytes=size,
             reloptions=options or [],valid=valid,ready=ready,partial=partial,
             pending=pending,pending_status=status)


class GinIndexAcceptance(TestCase):
    def test_fresh_maintained_and_write_churn(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        mode=os.getenv("IW6_SCALE","moderate")
        samples=int(os.getenv("IW66_SAMPLES","20"))
        self.assertTrue(5<=samples<=50)
        owner,target,staff=seed_population()
        refresh_customer_command()
        self.client.force_login(staff["support"].user)
        with connection.cursor() as cursor:
            for table in ("accounts_user","accounts_clientprofile","accounts_photographerprofile"):
                cursor.execute(f"ANALYZE {table}")
            cursor.execute("SET LOCAL statement_timeout = '15000ms'")
        legacy=reverse("internal_ops:customers")
        operational=reverse("internal_ops:customer_cohort")
        routes=(("legacy_business",legacy,"Synthetic studio"),
                ("common_business",operational,"Synthetic studio"),
                ("no_match",operational,"NoSuchNameZZZ"))
        def measure(stage):
            report_gin_indexes(stage,mode)
            results={}
            for name,url,term in routes:
                elapsed=[]; candidate=[]; expected=None; max_queries=0
                for _ in range(samples):
                    probe=CustomerSQL()
                    start=perf_counter()
                    with connection.execute_wrapper(probe):
                        response=self.client.get(url,{"q":term})
                    elapsed.append((perf_counter()-start)*1000)
                    candidate.append(sum(ms for sql,_,_,ms in probe.rows if "directory_branch_" in sql))
                    max_queries=max(max_queries,len(probe.rows))
                    self.assertEqual(response.status_code,200)
                    ids=[r["pk"] for r in response.context["rows"]]
                    self.assertEqual(len(ids),0 if name=="no_match" else 50)
                    self.assertEqual(len(ids),len(set(ids)))
                    if expected is None: expected=ids
                    self.assertEqual(ids,expected)
                    self.assertLessEqual(len(probe.rows),10)
                results[name]=expected
                emit("GIN_BENCH",stage=stage,mode=mode,scenario=name,samples=samples,
                     mean_ms=round(mean(elapsed),3),p95_ms=round(percentile(elapsed,.95),3),
                     candidate_mean_ms=round(mean(candidate),3),
                     candidate_p95_ms=round(percentile(candidate,.95),3),
                     queries_max=max_queries,target_met=mean(elapsed)<=250 and percentile(elapsed,.95)<=400)
            return results
        fresh=measure("fresh")
        # gin_clean_pending_list returns pages removed, even when pgstattuple
        # is unavailable. Only run on the disposable test database.
        for name in GIN_NAMES:
            with connection.cursor() as cursor:
                started=perf_counter()
                cursor.execute("SELECT gin_clean_pending_list(%s::regclass)",[name])
                pages=cursor.fetchone()[0]
            emit("GIN_CLEAN",mode=mode,index=name,pages_removed=pages,
                 elapsed_ms=round((perf_counter()-started)*1000,3))
        self.assertEqual(measure("maintained"),fresh)
        # Nonmatching nonempty values exercise real partial-index writes.
        # Leave pending lists untouched after churn; never warm via cleaning.
        count=2000 if mode=="enterprise" else 500
        for batch in range(3):
            users=User.objects.bulk_create([
                User(email=f"iw653-churn-{batch}-{i}@example.invalid",password="!",
                     first_name="ChurnAlpha",last_name="ChurnBeta")
                for i in range(count)],batch_size=500)
            ClientProfile.objects.bulk_create([
                ClientProfile(user=u,display_name="ChurnGamma") for u in users],batch_size=500)
            PhotographerProfile.objects.bulk_create([
                PhotographerProfile(user=u,slug=f"iw653-churn-{batch}-{i}",
                                    display_name="ChurnDelta",business_name="ChurnEpsilon")
                for i,u in enumerate(users[:count//10])],batch_size=500)
            # Exercise update and blank transitions as well as inserts.
            User.objects.filter(pk__in=[u.pk for u in users[::2]]).update(first_name="",last_name="")
            ClientProfile.objects.filter(user_id__in=[u.pk for u in users[::2]]).update(display_name="")
            PhotographerProfile.objects.filter(user_id__in=[u.pk for u in users[:count//10:2]]).update(display_name="",business_name="")
        self.assertEqual(measure("write_churn"),fresh)
        # This diagnostic suite reports latency without replacing or relaxing
        # the original fresh-write strict 57-scenario acceptance gate.
        emit("GIN_SUMMARY",mode=mode,stages=3,scenarios=9,correctness="passed")

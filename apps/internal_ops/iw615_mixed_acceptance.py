"""Committed PostgreSQL mixed-route workload, scoped audit reconciliation.

Sequential budgets are strict. Multiworker throughput and latency are measured
for capacity planning; no production concurrency SLA inferred from local tests.
"""
import os
from collections import Counter
from datetime import timedelta
from apps.accounts.models import User
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
from threading import Barrier
from time import perf_counter
from django.db import connection,connections
from django.test import Client,TransactionTestCase
from django.urls import reverse
from .iw3_fixtures import assert_test_database
from .iw6_concurrency_acceptance import seed_population
from .iw6_baseline_acceptance import CustomerSQL,emit,percentile
from .customer_command import refresh_customer_command,utc_day
from .customer_segments import refresh_customer_segments
from .models import InternalAuditEvent
from django.utils import timezone

class MixedOperationsAcceptance(TransactionTestCase):
    def test_mixed_committed_requests(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        owner,target,staff=seed_population()
        older=list(User.objects.filter(client_profile__isnull=False).order_by('pk').values_list('pk',flat=True)[:1000])
        User.objects.filter(pk__in=older).update(date_joined=timezone.now()-timedelta(days=15),onboarding_completed=False)
        refresh_customer_command();refresh_customer_segments()
        day=utc_day(timezone.now()).isoformat()
        studio=owner.photographer_profile.pk
        routes=[
            ("directory",reverse("internal_ops:customers"),{},10,None),
            ("common_business",reverse("internal_ops:customer_cohort"),{"q":"Synthetic studio"},10,None),
            ("customer",reverse("internal_ops:customer_detail",args=[target.pk]),{},15,("internal.customer.view",str(target.pk))),
            ("heavy_customer",reverse("internal_ops:customer_detail",args=[owner.pk]),{},15,("internal.customer.view",str(owner.pk))),
            ("photographers",reverse("internal_ops:photographer_list"),{},12,None),
            ("workspace",reverse("internal_ops:photographer_detail",args=[studio]),{},15,("internal.photographer.view",str(studio))),
            ("segments",reverse("internal_ops:customer_segments"),{},10,None),
            ("segment_cohort",reverse("internal_ops:customer_segment_detail",args=["onboarding_7d"]),{"as_of":day},12,None),
            ("notes",reverse("internal_ops:customer_notes",args=[target.pk]),{},12,("internal.customer.note.view",str(target.pk))),
        ]
        rounds=int(os.getenv("IW615_ROUNDS","3"))
        self.assertTrue(2<=rounds<=10)
        actions={action[0] for _,_,_,_,action in routes if action}
        def counts():
            from django.db.models import Count
            return Counter({(row["actor_id"],row["action"],row["target_id"]):row["n"]
                for row in InternalAuditEvent.objects.filter(action__in=actions).order_by()
                .values("actor_id","action","target_id").annotate(n=Count("pk"))})
        for workers in (1,5,10,20):
            barrier=Barrier(workers+1,timeout=60)
            clients=[]
            expected=Counter()
            for i in range(workers):
                profile=staff["support" if i%2==0 else "executive"]
                client=Client(raise_request_exception=False);client.force_login(profile.user)
                clients.append(client)
                for _,_,_,_,audit in routes:
                    if audit: expected[(profile.pk,*audit)]+=rounds
            before=counts()
            def work(client):
                try:
                    assert_test_database()
                    with connection.cursor() as cursor:
                        cursor.execute("SET statement_timeout = '15000ms'")
                    barrier.wait()
                    records=[]
                    for _ in range(rounds):
                        for name,url,params,budget,_ in routes:
                            probe=CustomerSQL()
                            started=perf_counter()
                            with connection.execute_wrapper(probe):
                                response=client.get(url,params)
                            elapsed=(perf_counter()-started)*1000
                            sql_ms=sum(ms for _,_,_,ms in probe.rows)
                            candidate_ms=sum(ms for sql,_,_,ms in probe.rows
                                             if "directory_branch_" in sql or "directory_probe" in sql)
                            records.append((name,response.status_code,elapsed,len(probe.rows),budget,
                                            sql_ms,candidate_ms))
                    return records
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures=[pool.submit(work,c) for c in clients]
                started=perf_counter()
                barrier.wait()
                records=[r for f in futures for r in f.result()]
                elapsed=perf_counter()-started
            after=counts()
            delta={k:after[k]-before[k] for k in after.keys()|before.keys() if after[k]!=before[k]}
            errors=sum(status!=200 for _,status,_,_,_,_,_ in records)
            times=[ms for _,_,ms,_,_,_,_ in records]
            emit("IW615_MIXED",workers=workers,requests=len(records),errors=errors,throughput_rps=round(len(records)/elapsed,3),
                 mean_ms=round(mean(times),3),p95_ms=round(percentile(times,.95),3),
                 audit_integrity=delta==dict(expected),expected_audits=sum(expected.values()),actual_audits=sum(delta.values()))
            self.assertEqual(len(records),workers*rounds*len(routes))
            self.assertEqual(errors,0)
            self.assertEqual(delta,dict(expected))
            for name,_,_,budget,_ in routes:
                chosen=[(ms,q,sql_ms,candidate_ms) for route,_,ms,q,_,sql_ms,candidate_ms in records if route==name]
                timings=[ms for ms,_,_,_ in chosen]
                maxq=max(q for _,q,_,_ in chosen)
                sql_times=[sql_ms for _,_,sql_ms,_ in chosen]
                residual=[max(0,ms-sql_ms) for ms,_,sql_ms,_ in chosen]
                candidate_times=[candidate_ms for _,_,_,candidate_ms in chosen]
                # Sanitized timings only; residual includes ORM fetch/render,
                # middleware, Python scheduling and other non-execute costs.
                emit("IW615_ROUTE",workers=workers,route=name,mean_ms=round(mean(timings),3),
                     p95_ms=round(percentile(timings,.95),3),queries_max=maxq,
                     sql_execute_mean_ms=round(mean(sql_times),3),
                     sql_execute_p95_ms=round(percentile(sql_times,.95),3),
                     directory_candidate_mean_ms=round(mean(candidate_times),3),
                     directory_candidate_p95_ms=round(percentile(candidate_times,.95),3),
                     residual_p95_ms=round(percentile(residual,.95),3))
                self.assertLessEqual(maxq,budget,(workers,name))
                if workers==1:
                    self.assertLessEqual(mean(timings),250,name)
                    self.assertLessEqual(percentile(timings,.95),400,name)

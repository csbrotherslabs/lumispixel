"""Explicit isolated PostgreSQL snapshot-read scale gate (not default discovery)."""
import json
import math
from datetime import timedelta
from statistics import median
from time import perf_counter

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from .intelligence_contracts import Period, fresh_actor
from .intelligence_snapshots import _current_day, sync_registry
from .iw14_models import ProductEvent, ProductWorkspaceDay
from .iw14_workspace import TABS, _report
from .iw3_fixtures import assert_test_database
from .models import MetricAggregationRun, MetricSnapshot


class GrowthScaleAcceptance(TestCase):
    def seed_accounts(self, start, stop, workspace_stop):
        User = get_user_model()
        for offset in range(start, stop, 1000):
            end = min(offset+1000, stop)
            users = User.objects.bulk_create([
                User(email=f"iw14-scale-{i}@example.invalid",password="!",
                     email_verified=True,account_status=User.AccountStatus.ACTIVE)
                for i in range(offset,end)],batch_size=1000)
            PhotographerProfile.objects.bulk_create([
                PhotographerProfile(user=user,slug=f"iw14-scale-{i}",business_name="Synthetic studio")
                for i,user in zip(range(offset,end),users) if i<workspace_stop],batch_size=1000)

    def seed_facts(self, previous, total, workspaces):
        # Direct synthetic history, not a producer/capture or reconciliation benchmark.
        ids=list(PhotographerProfile.objects.filter(slug__startswith="iw14-scale-")
                 .order_by("pk").values_list("pk",flat=True))
        self.assertEqual(len(ids),workspaces)
        table=connection.ops.quote_name(ProductEvent._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(f"""INSERT INTO {table}
                (workspace_id,kind,schema_version,policy_version,source_digest,occurred_at,received_at,projected_at)
                SELECT (%s::bigint[])[1+((i-1) %% %s)::int],
                    'crm.lead_created',1,1,encode(sha256(convert_to('iw14-scale:'||i,'UTF8')),'hex'),
                    CURRENT_TIMESTAMP-((i %% 400)+1)*interval '1 day',CURRENT_TIMESTAMP,NULL
                FROM generate_series(%s,%s) AS s(i)""",[ids,workspaces,previous+1,total])
            cursor.execute("ANALYZE "+table)
        self.assertEqual(ProductEvent.objects.count(),total)

    def test_snapshot_read_budget_at_two_scales(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        admin=get_user_model().objects.create_superuser(email="iw14-scale-admin@example.invalid")
        actor=fresh_actor(admin)
        self.client.force_login(admin)
        now=timezone.now()
        end=_current_day(now).start
        definitions=sync_registry()
        for offset in range(1,401):
            start=end-timedelta(days=offset)
            period=Period(start,start+timedelta(days=1))
            run=MetricAggregationRun.objects.create(requested_start=start,requested_end=period.end,
                status=MetricAggregationRun.Status.SUCCEEDED,finished_at=now)
            MetricSnapshot.objects.bulk_create([
                MetricSnapshot(definition=definitions[key],run=run,period_start=start,
                    period_end=period.end,calculated_at=now,value=value,dimension=dimension,status="measured")
                for key,value,dimension in (("customer.registrations",25,""),
                    ("growth.activation_cohort_size",20,""),("growth.activated_workspaces",10,""),
                    ("growth.activation_rate",50,""),("growth.observed_events",100,""),
                    ("growth.retention_cohort_size",20,""),("growth.retained_workspaces",10,""),
                    ("growth.activity_retention_rate",50,""),("finance.platform_revenue",100,"USD"))])
        period=Period(end-timedelta(days=90),end)
        url=reverse("internal_ops:growth")+"?days=90"
        def selector():
            return _report(actor,TABS["overview"][3],TABS["overview"][4],period,"USD")
        def page():
            response=self.client.get(url)
            self.assertEqual(response.status_code,200)
            return response
        previous_accounts=previous_facts=0
        previous_queries={}
        for accounts,workspaces,facts in ((10000,1000,100000),(100000,10000,1000000)):
            # Add photographer accounts first, then ordinary accounts at separate offsets.
            self.seed_accounts(0 if not previous_accounts else 1000,workspaces,workspaces)
            self.seed_accounts(100000+(9000 if previous_accounts else 0),
                               100000+accounts-workspaces,0)
            self.assertEqual(get_user_model().objects.filter(email__startswith="iw14-scale-",
                email__endswith="@example.invalid").exclude(pk=admin.pk).count(),accounts)
            self.seed_facts(previous_facts,facts,workspaces)
            previous_accounts,previous_facts=accounts,facts
            # Synthetic snapshot fixture deliberately does not attest source completeness.
            for name,fn,query_budget,time_budget in (
                    ("selector",selector,5,250),("overview",page,15,400)):
                fn()
                fn()
                timings,queries=[],[]
                for _ in range(20):
                    start=perf_counter()
                    with CaptureQueriesContext(connection) as captured:
                        fn()
                    timings.append((perf_counter()-start)*1000)
                    queries.append(len(captured))
                    sql=" ".join(q["sql"].lower() for q in captured)
                    for model in (ProductEvent,ProductWorkspaceDay):
                        self.assertNotIn(model._meta.db_table.lower(),sql)
                p95=sorted(timings)[math.ceil(len(timings)*.95)-1]
                print("IW14_SCALE "+json.dumps({"accounts":accounts,"workspaces":workspaces,
                    "events":facts,"snapshot_days":400,"operation":name,"warm_samples":len(timings),
                    "p50_ms":round(median(timings),2),"p95_ms":round(p95,2),"max_queries":max(queries),
                    "p95_budget_ms":time_budget,"query_budget":query_budget}),flush=True)
                with self.subTest(accounts=accounts,operation=name):
                    self.assertLessEqual(max(queries),query_budget)
                    self.assertLessEqual(p95,time_budget)
                    if name in previous_queries:
                        self.assertLessEqual(max(queries),previous_queries[name]+2)
                previous_queries[name]=max(queries)

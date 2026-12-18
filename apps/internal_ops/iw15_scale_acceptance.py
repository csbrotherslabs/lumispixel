"""Explicit PostgreSQL synthetic reporting scale gate; no real data or delivery."""
import json
import math
from datetime import timedelta
from hashlib import sha256
from statistics import median
from time import perf_counter
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from .iw3_fixtures import assert_test_database
from .intelligence_snapshots import _current_day, sync_registry
from .models import MetricAggregationRun, MetricDefinition, MetricSnapshot
from .reporting.models import ReportArtifact, ReportRequest, ReportRun, ReportSchedule
from .reporting.registry import REPORTS
from .reporting.rendering import MAX_ROWS, render, snapshot
from .reporting.preview import preview
from .intelligence_contracts import Period


class ReportingScaleAcceptance(TestCase):
    def seed_metadata(self, previous, total, schedule_previous, schedule_total):
        # Metadata-focused workload; one-byte synthetic payload, no render or
        # external activity. Insert consistent request/attempt/artifact linkage.
        end=self.end
        definition=REPORTS["GR01"]
        for offset in range(previous,total,1000):
            n=min(1000,total-offset)
            rows=ReportRequest.objects.bulk_create([
                ReportRequest(owner=self.owner,token=uuid4(),report_key=definition.key,
                    definition_version=definition.version,format="csv",
                    period_start=end-timedelta(days=90),period_end=end)
                for _ in range(n)],batch_size=1000)
            attempts=ReportRun.objects.bulk_create([ReportRun(request=row,attempt=1) for row in rows],batch_size=1000)
            ReportRun.objects.filter(pk__in=[a.pk for a in attempts]).update(
                status="succeeded",finished_at=timezone.now())
            ReportArtifact.objects.bulk_create([
                ReportArtifact(request=row,run=attempt,payload=b"x",byte_count=1,
                    checksum=sha256(b"x").hexdigest(),source_digest="0"*64,
                    expires_at=timezone.now()+timedelta(days=7))
                for row,attempt in zip(rows,attempts)],batch_size=1000)
        for offset in range(schedule_previous,schedule_total,1000):
            ReportSchedule.objects.bulk_create([
                ReportSchedule(owner=self.owner,token=uuid4(),report_key=definition.key,
                    definition_version=definition.version,format="csv",cadence="daily",
                    next_due_at=end+timedelta(days=1))
                for _ in range(min(1000,schedule_total-offset))],batch_size=1000)

    def seed_history(self):
        definitions=sync_registry()
        now=timezone.now()
        canonical=definitions['customer.registrations']
        self.noise_definition=MetricDefinition.objects.create(key=canonical.key,version=canonical.version+1000,
            label=canonical.label,unit=canonical.unit,kind=canonical.kind,capability=canonical.capability,
            source=canonical.source,description=canonical.description,freshness_seconds=canonical.freshness_seconds)
        self.noise_run=MetricAggregationRun.objects.create(requested_start=self.end-timedelta(days=12000),
            requested_end=self.end,status=MetricAggregationRun.Status.SUCCEEDED,finished_at=now)
        for offset in range(1,401):
            start=self.end-timedelta(days=offset)
            end=start+timedelta(days=1)
            run=MetricAggregationRun.objects.create(requested_start=start,requested_end=end,
                status=MetricAggregationRun.Status.SUCCEEDED,finished_at=now)
            MetricSnapshot.objects.bulk_create([
                MetricSnapshot(definition=definitions[key],run=run,period_start=start,
                    period_end=end,calculated_at=now,value=value,dimension="",status="measured")
                for key,value in (("customer.registrations",25),("growth.activation_cohort_size",20),
                    ("growth.activated_workspaces",10),("growth.activation_rate",50),
                    ("growth.retention_cohort_size",20),("growth.retained_workspaces",10),
                    ("growth.activity_retention_rate",50))])

    def seed_unselected_history(self, previous, total):
        # Deliberately unselected version + historical windows, not authoritative
        # source data. PostgreSQL bulk SQL avoids materializing a million objects.
        table=connection.ops.quote_name(MetricSnapshot._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(f"""INSERT INTO {table}
                (definition_id,run_id,dimension,period_start,period_end,calculated_at,status,value)
                SELECT %s,%s,'',%s::timestamptz-((i/92)+500)*interval '1 day',
                    %s::timestamptz-((i/92)+500)*interval '1 day'+((i %% 92)+1)*interval '1 day',
                    CURRENT_TIMESTAMP,'measured',1
                FROM generate_series(%s,%s) AS s(i)""",
                [self.noise_definition.pk,self.noise_run.pk,self.end,self.end,previous,total-1])
        self.assertEqual(MetricSnapshot.objects.filter(definition=self.noise_definition).count(),total)

    def test_rendered_read_and_admission_budgets(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        self.owner=get_user_model().objects.create_superuser(email="iw15-scale@example.invalid")
        self.client.force_login(self.owner)
        self.end=_current_day(timezone.now()).start
        self.seed_history()
        start=(self.end-timedelta(days=90)).date().isoformat()
        end=(self.end-timedelta(days=1)).date().isoformat()
        url=reverse("internal_ops:reporting")
        params={"start":start,"end":end}
        def get(tab,key=None):
            query={"tab":tab}
            if key:
                query.update(params,report=key)
            response=self.client.get(url,query)
            self.assertEqual(response.status_code,200)
            if key:
                registrations=next(m for m in response.context["metrics"] if m["key"]=="customer.registrations")
                self.assertEqual(registrations["current"]["state"],"measured")
                self.assertEqual(registrations["current"]["display"],"2,250")
            else:
                self.assertEqual(len(response.context["records"]),20)
            return response
        def admit():
            token=uuid4()
            response=self.client.post(reverse("internal_ops:reporting_action"),
                dict(params,action="generate",report="GR01",format="csv",token=str(token)))
            self.assertEqual(response.status_code,302)
            return token
        previous=previous_schedules=previous_history=0
        previous_queries={}
        for total,schedules,history in ((1000,100,100000),(100000,10000,1000000)):
            self.seed_unselected_history(previous_history,history)
            self.seed_metadata(previous,total,previous_schedules,schedules)
            self.assertEqual(ReportArtifact.objects.count(),total)
            self.assertEqual(ReportSchedule.objects.count(),schedules)
            # Refresh planner statistics after bulk inserts on the isolated DB.
            with connection.cursor() as cursor:
                for model in (ReportRequest,ReportRun,ReportArtifact,ReportSchedule,MetricSnapshot):
                    cursor.execute("ANALYZE "+connection.ops.quote_name(model._meta.db_table))
            for name,fn,budget in (("preview",lambda:get("catalog","GR01"),750),
                                  ("overview",lambda:get("overview","EX01"),500),
                                  ("library",lambda:get("library"),350),
                                  ("admit",admit,300)):
                warm=[fn(),fn()]
                timings,queries,tokens=[],[],[]
                for _ in range(20):
                    began=perf_counter()
                    with CaptureQueriesContext(connection) as captured:
                        result=fn()
                    timings.append((perf_counter()-began)*1000)
                    queries.append(len(captured))
                    if name=="admit":
                        tokens.append(result)
                    if name=="library":
                        # No binary column fetched on owner metadata listing.
                        for query in captured:
                            sql=query["sql"].lower()
                            if "select" in sql and ReportArtifact._meta.db_table.lower() in sql:
                                self.assertNotIn('"payload"',sql)
                if name=="admit":
                    self.assertEqual(ReportRequest.objects.filter(owner=self.owner,token__in=tokens+warm).count(),22)
                p95=sorted(timings)[math.ceil(.95*len(timings))-1]
                print("IW15_SCALE "+json.dumps({"artifacts":total,"schedules":schedules,
                    "snapshot_days":400,"unselected_snapshot_rows":history,"operation":name,"samples":len(timings),
                    "p50_ms":round(median(timings),2),"p95_ms":round(p95,2),
                    "max_queries":max(queries),"p95_budget_ms":budget}),flush=True)
                with self.subTest(artifacts=total,operation=name):
                    self.assertLessEqual(p95,budget)
                    if name in previous_queries:
                        self.assertLessEqual(max(queries),previous_queries[name]+2)
                previous_queries[name]=max(queries)
            previous,previous_schedules,previous_history=total,schedules,history
        # Current bounded artifact policy is intentionally below discovery's
        # proposed 10k/100k export sizes. Measure the supported report size;
        # do not silently raise the limit or claim larger exports are supported.
        document=snapshot(preview(self.owner,"GR01",Period(self.end-timedelta(days=92),self.end)))
        self.assertGreater(len(document["rows"]),0)
        self.assertLessEqual(len(document["rows"]),MAX_ROWS)
        for fmt,seconds in (("pdf",10),("xlsx",30),("csv",60)):
            began=perf_counter()
            data=render(document,fmt)
            elapsed=perf_counter()-began
            print("IW15_RENDER "+json.dumps({"format":fmt,"rows":len(document["rows"]),
                "bytes":len(data),"seconds":round(elapsed,3),"budget_seconds":seconds}),flush=True)
            self.assertLessEqual(elapsed,seconds)

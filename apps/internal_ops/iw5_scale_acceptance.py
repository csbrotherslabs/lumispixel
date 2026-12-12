"""Explicit local PostgreSQL benchmark; no production or remote connections.

Reports Django test-client latency, not browser or production-network latency.
Full scale opt-in: IW5_SCALE_FULL=1. Strict local mean/p95 opt-in: IW5_STRICT_LATENCY=1.
"""
import json
import math
import os
from statistics import median, mean
from datetime import timedelta
from time import perf_counter

from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from .iw3_fixtures import assert_test_database, seed_workspaces, seed_clients, seed_audits
from .models import MetricSnapshot, MetricAggregationRun
from .intelligence_contracts import REGISTRY, Period
from .intelligence_snapshots import sync_registry, _current_day, capture
from .intelligence_dashboard import dashboard_intelligence
from .intelligence_reconciliation import WEIGHTED


class RequestSQL:
    """Connection execution wrapper survives Django request-start log reset."""
    def __init__(self):
        self.rows=[]

    def __call__(self, execute, sql, params, many, context):
        started=perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            self.rows.append((sql, params, many, (perf_counter()-started)*1000))

    def group(self, sql):
        text=sql.lower()
        if "internal_ops_metricsnapshot" in text:
            return "snapshots"
        if "internal_ops_internalauditevent" in text:
            return "audit_count" if "count(" in text else ("audit_read" if text.lstrip().startswith("select") else "audit_write")
        return "other"

    def report(self):
        groups={}
        for sql,params,many,ms in self.rows:
            key=self.group(sql)
            entry=groups.setdefault(key,{"queries":0,"ms":0})
            entry["queries"]+=1
            entry["ms"]+=ms
        return {k:{"queries":v["queries"],"ms":round(v["ms"],3)} for k,v in groups.items()}

    def plans(self):
        # Only SELECT statements on synthetic database. Never emit raw SQL,
        # bind parameters or plan conditions; report structural metrics only.
        assert_test_database()
        for sql,params,many,ms in self.rows:
            group=self.group(sql)
            if many or group not in ("audit_count","audit_read","snapshots") or not sql.lstrip().upper().startswith("SELECT"):
                continue
            with connection.cursor() as cursor:
                cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+sql,params)
                plan=cursor.fetchone()[0]
            if isinstance(plan,str):
                plan=json.loads(plan)
            root=plan[0]
            nodes=[]
            def walk(node):
                nodes.append({k:node[k] for k in ("Node Type","Relation Name","Index Name","Actual Rows","Actual Loops","Rows Removed by Filter","Shared Hit Blocks","Shared Read Blocks") if k in node})
                for child in node.get("Plans",[]):
                    walk(child)
            walk(root["Plan"])
            yield {"group":group,"execution_ms":root.get("Execution Time"),"planning_ms":root.get("Planning Time"),"nodes":nodes}


def percentile95(samples):
    return sorted(samples)[math.ceil(.95*len(samples))-1]


def seed_history(days, now):
    assert_test_database()
    today=_current_day(now).start
    definitions=sync_registry()
    derived={k:(num,den,scale) for k,(num,den,scale) in WEIGHTED.items()}
    for offset in range(days,0,-1):
        start=today-timedelta(days=offset)
        end=start+timedelta(days=1)
        run=MetricAggregationRun.objects.create(requested_start=start,requested_end=end,status="partial",finished_at=now)
        rows=[]
        for key,contract in REGISTRY.items():
            # Synthetic historical observations, never reconstructed real data.
            if contract.unit=="currency":
                dims=("USD","EUR") if key in ("finance.gross_payments","finance.refund_volume","finance.outstanding","finance.overdue_value") else ("",)
            elif key in ("employee.by_department","subscription.active_by_plan","subscription.by_provider_status"):
                dims=("",)
            else:
                dims=("",)
            for dim in dims:
                unavailable=(key in ("finance.platform_revenue","finance.applied_credits","ai.processing_cost","storage.provider_cost","storage.quota_utilization","system.dependency_health","support.sla_compliance") or (contract.unit=="currency" and not dim))
                value=None if unavailable else (0 if key in ("employee.by_department","subscription.active_by_plan","subscription.by_provider_status") else 10)
                if key in derived and not unavailable:
                    value=derived[key][2] # equal synthetic numerator and denominator
                rows.append(MetricSnapshot(definition=definitions[key],run=run,dimension=dim,
                    period_start=start,period_end=end,calculated_at=end-timedelta(minutes=5),
                    status="unavailable" if unavailable else "measured",value=value))
        MetricSnapshot.objects.bulk_create(rows,batch_size=500)


class ExecutiveScaleAcceptance(TestCase):
    def test_populated_history_and_source_scale(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        full=os.getenv("IW5_SCALE_FULL")=="1"
        workspaces,customers,audits,days=(10000,100000,1000000,400) if full else (1000,10000,10000,180)
        admin=User.objects.create_superuser(email="iw511-scale@example.invalid",password="test")
        self.client.force_login(admin)
        now=timezone.now()
        today=_current_day(now).start
        period=Period(today-timedelta(days=1),today)
        url=reverse("internal_ops:dashboard")

        failures=[]

        def measure(label):
            for n in (7,30,90):
                probe=RequestSQL()
                started=perf_counter()
                with connection.execute_wrapper(probe):
                    response=self.client.get(url,{"days":str(n)})
                profile_ms=(perf_counter()-started)*1000
                self.assertEqual(response.status_code,200)
                self.assertGreater(len(probe.rows),0,"Request SQL instrumentation captured no statements")
                self.assertLessEqual(len(probe.rows),15)
                groups=probe.report()
                self.assertEqual(groups.get("snapshots",{}).get("queries"),1)
                self.assertEqual(groups.get("audit_write",{}).get("queries"),1)
                self.assertEqual(groups.get("audit_count",{}).get("queries"),1)
                self.assertEqual(groups.get("audit_read",{}).get("queries"),1)
                print("IW5_PROFILE "+json.dumps({"stage":label,"days":n,"request_ms":round(profile_ms,3),"sql_ms":round(sum(row[3] for row in probe.rows),3),"groups":groups},sort_keys=True))
                if label=="large" and os.getenv("IW5_EXPLAIN")=="1":
                    for plan in probe.plans():
                        print("IW5_PLAN "+json.dumps({"days":n,**plan},sort_keys=True))
                samples=[]
                # Discard warm-up; identical request path and period per sample.
                for _ in range(30):
                    started=perf_counter()
                    response=self.client.get(url,{"days":str(n)})
                    samples.append((perf_counter()-started)*1000)
                    self.assertEqual(response.status_code,200)
                record={"stage":label,"days":n,"samples":len(samples),"queries":len(probe.rows),
                    "mean_ms":round(mean(samples),3),"median_ms":round(median(samples),3),
                    "p95_ms":round(percentile95(samples),3),"response_bytes":len(response.content)}
                print("IW5_BENCH "+json.dumps(record,sort_keys=True))
                if os.getenv("IW5_STRICT_LATENCY")=="1":
                    if record["p95_ms"]>400 or record["mean_ms"]>250:
                        failures.append({"stage":label,"days":n,"p95_ms":record["p95_ms"],"mean_ms":record["mean_ms"]})

        seed_workspaces(0,10)
        seed_audits(10)
        capture(admin,period)
        measure("small")
        seed_workspaces(10,workspaces-10)
        seed_clients(customers-workspaces)
        seed_audits(audits-10,start=10)
        # Capture before synthetic history: no unique-grain collisions.
        MetricSnapshot.objects.all().delete()
        seed_history(days,now)
        started=perf_counter()
        run=capture(admin,period)
        elapsed=(perf_counter()-started)*1000
        self.assertEqual(run.status,"partial")
        dashboard=dashboard_intelligence(admin,None,"90")
        cards={c["key"]:c for section in dashboard["sections"] for c in section["cards"]}
        self.assertEqual(cards["customer.registered"]["values"][0]["value"],customers)
        self.assertEqual(cards["storage.logical_bytes"]["values"][0]["value"],workspaces*2048)
        print("IW5_SCALE "+json.dumps({"full":full,"customers":customers,"workspaces":workspaces,
            "seeded_audits":audits,"history_days":days,"snapshot_rows":MetricSnapshot.objects.count(),
            "capture_ms":round(elapsed,3)},sort_keys=True))
        measure("large")
        self.assertFalse(failures,f"Latency target exceeded: {failures}")

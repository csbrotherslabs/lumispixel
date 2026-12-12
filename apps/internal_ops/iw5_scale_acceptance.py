"""Explicit local PostgreSQL benchmark; no production or remote connections.

Reports Django test-client latency, not browser or production-network latency.
Full scale opt-in: IW5_SCALE_FULL=1. Strict local p95 opt-in: IW5_STRICT_LATENCY=1.
"""
import json
import math
import os
from statistics import median, mean
from datetime import timedelta
from time import perf_counter
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from .iw3_fixtures import assert_test_database, seed_workspaces, seed_clients, seed_audits
from .models import MetricSnapshot, MetricAggregationRun
from .intelligence_contracts import REGISTRY, Period
from .intelligence_snapshots import sync_registry, _current_day, capture
from .intelligence_dashboard import dashboard_intelligence
from .intelligence_reconciliation import WEIGHTED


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

        def measure(label):
            for n in (7,30,90):
                with CaptureQueriesContext(connection) as queries:
                    response=self.client.get(url,{"days":str(n)})
                self.assertEqual(response.status_code,200)
                self.assertLessEqual(len(queries),15)
                with self.assertNumQueries(1):
                    dashboard_intelligence(admin,None,str(n))
                samples=[]
                # Discard warm-up; identical request path and period per sample.
                for _ in range(30):
                    started=perf_counter()
                    response=self.client.get(url,{"days":str(n)})
                    samples.append((perf_counter()-started)*1000)
                    self.assertEqual(response.status_code,200)
                record={"stage":label,"days":n,"samples":len(samples),"queries":len(queries),
                    "mean_ms":round(mean(samples),3),"median_ms":round(median(samples),3),
                    "p95_ms":round(percentile95(samples),3),"response_bytes":len(response.content)}
                print("IW5_BENCH "+json.dumps(record,sort_keys=True))
                if os.getenv("IW5_STRICT_LATENCY")=="1":
                    self.assertLessEqual(record["p95_ms"],400)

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

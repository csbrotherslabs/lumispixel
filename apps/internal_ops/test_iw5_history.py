"""IW5.9 isolated acceptance: history, reconciliation and scheduler fencing."""
from datetime import timedelta
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import connection, close_old_connections, connections
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from apps.accounts.models import User
from .models import MetricAggregationLease, MetricAggregationRun, MetricSnapshot
from .intelligence_contracts import Period, Reading
from .intelligence_snapshots import sync_registry, _current_day, _capture
from .intelligence_reconciliation import reconcile_readings
from .intelligence_history import trend, summarize, compare
from .intelligence_aggregation import scheduled_capture, backfill, retention_preview, aggregation_health
from .tasks import aggregate_intelligence


class HistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw59-admin@example.com",password="test")
        cls.outsider=User.objects.create_user(email="iw59-guest@example.com",password="test")
        cls.defs=sync_registry()

    def setUp(self):
        self.end=_current_day(timezone.now()).start
        self.period=Period(self.end-timedelta(days=2),self.end)

    def day(self, offset):
        start=self.end-timedelta(days=offset)
        return Period(start,start+timedelta(days=1))

    def run_for(self,bucket):
        return MetricAggregationRun.objects.create(requested_start=bucket.start,requested_end=bucket.end,
            status="partial",finished_at=timezone.now())

    def put(self,key,bucket,value,dimension="",run=None,stale=False):
        run=run or self.run_for(bucket)
        return MetricSnapshot.objects.create(definition=self.defs[key],run=run,dimension=dimension,
            period_start=bucket.start,period_end=bucket.end,calculated_at=bucket.end-timedelta(minutes=5),
            status="measured" if value is not None else "unavailable",value=value,
            refresh_failed_at=timezone.now() if stale else None)

    def test_additive_flow_ignores_overlapping_window(self):
        self.put("customer.registrations",self.day(2),3)
        self.put("customer.registrations",self.day(1),7)
        self.put("customer.registrations",self.period,99)
        self.assertEqual(summarize(self.admin,"customer.registrations",self.period)["value"],10)
        self.assertEqual(len(trend(self.admin,"customer.registrations",self.period)),2)

    def test_missing_day_is_not_zero(self):
        self.put("customer.registrations",self.day(1),0)
        result=summarize(self.admin,"customer.registrations",self.period)
        self.assertIsNone(result["value"])
        self.assertEqual(result["coverage"],1)

    def test_stock_uses_last_day_not_sum(self):
        self.put("customer.registered",self.day(2),100)
        self.put("customer.registered",self.day(1),110)
        self.assertEqual(summarize(self.admin,"customer.registered",self.period)["value"],110)

    def test_weighted_duration_uses_totals_and_same_run(self):
        for offset,n,total in ((2,100,200),(1,10,80)):
            bucket=self.day(offset)
            run=self.run_for(bucket)
            self.put("support.response_count",bucket,n,run=run)
            self.put("support.response_total_seconds",bucket,total,run=run)
        result=summarize(self.admin,"support.response_seconds",self.period)
        self.assertEqual(result["value"],Decimal("2.545455"))
        MetricSnapshot.objects.filter(definition=self.defs["support.response_count"],
            period_start=self.day(1).start).update(run=self.run_for(self.day(1)))
        self.assertIsNone(summarize(self.admin,"support.response_seconds",self.period)["value"])

    def test_weighted_zero_denominator(self):
        for offset in (1,2):
            bucket=self.day(offset)
            run=self.run_for(bucket)
            self.put("email.provider_delivered",bucket,0,run=run)
            self.put("email.provider_accepted",bucket,0,run=run)
        self.assertIsNone(summarize(self.admin,"email.delivery_rate",self.period)["value"])

    def test_currency_never_imputes_or_combines(self):
        for offset in (1,2):
            self.put("finance.gross_payments",self.day(offset),10,"USD")
            self.put("finance.gross_payments",self.day(offset),20,"EUR")
        self.assertEqual(summarize(self.admin,"finance.gross_payments",self.period,"USD")["value"],20)
        self.assertIsNone(summarize(self.admin,"finance.gross_payments",self.period,"GBP")["value"])
        self.assertIsNone(summarize(self.admin,"finance.gross_payments",self.period)["value"])

    def test_compare_zero_baseline_and_stale(self):
        for offset,value in ((4,0),(3,0),(2,2),(1,3)):
            self.put("customer.registrations",self.day(offset),value)
        data=compare(self.admin,"customer.registrations",self.period)
        self.assertEqual(data["change"],5)
        self.assertIsNone(data["growth_percent"])
        MetricSnapshot.objects.filter(definition=self.defs["customer.registrations"],
            period_start=self.day(1).start).update(refresh_failed_at=timezone.now())
        self.assertIsNone(compare(self.admin,"customer.registrations",self.period)["change"])

    def test_history_queries_bounded_by_metric_not_days(self):
        with self.assertNumQueries(2):
            trend(self.admin,"customer.registrations",self.period)
        with self.assertNumQueries(2):
            trend(self.admin,"customer.registrations",Period(self.end-timedelta(days=30),self.end))

    def test_history_and_backfill_authorization(self):
        with self.assertRaises(PermissionDenied):
            trend(self.outsider,"customer.registered",self.period)
        with self.assertRaises(PermissionDenied):
            backfill(self.outsider,self.period)
        with self.assertRaises(ValidationError):
            backfill(self.admin,Period(self.end-timedelta(days=8),self.end))

    def test_backfill_never_writes_stock(self):
        runs=backfill(self.admin,self.period)
        self.assertEqual(len(runs),2)
        self.assertFalse(MetricSnapshot.objects.filter(definition__kind="stock").exists())
        self.assertTrue(MetricSnapshot.objects.filter(definition__kind="flow").exists())

    def test_reconciliation_withholds_inconsistent_family(self):
        run=_capture(self.period)
        # Reconciliation consumes a complete fresh registry-shaped set.
        from .intelligence_contracts import REGISTRY
        readings=[Reading(k,None,status="unavailable") for k in REGISTRY]
        overrides={"support.backlog":9,"support.open":1,"support.in_progress":1,"support.waiting_customer":1}
        readings=[Reading(r.key,overrides[r.key]) if r.key in overrides else r for r in readings]
        result={r.key:r for r in reconcile_readings(readings)}
        for key in overrides:
            self.assertEqual(result[key].status,"unavailable")

    @override_settings(IW5_AGGREGATION_ENABLED=False)
    def test_disabled_task_no_queries(self):
        with self.assertNumQueries(0):
            self.assertEqual(aggregate_intelligence.run(),{"status":"disabled"})

    def test_retention_preview_read_only_and_health(self):
        self.put("customer.registered",self.day(401),1)
        n=MetricSnapshot.objects.count()
        self.assertEqual(retention_preview(self.admin)["snapshots"],1)
        self.assertEqual(MetricSnapshot.objects.count(),n)
        self.assertEqual(aggregation_health(self.admin)["status"],"unavailable")


@override_settings(IW5_AGGREGATION_ENABLED=True)
class ScheduledCaptureTests(TransactionTestCase):
    def setUp(self):
        if connection.vendor!="postgresql":
            self.skipTest("PostgreSQL row locking acceptance")
        self.fixed=_current_day(timezone.now()).start+timedelta(hours=12)
        # Avoid a future reporting end (yesterday remains closed).
        MetricAggregationLease.objects.create(key="executive")

    def test_worker_duplicate_slot(self):
        with patch("apps.internal_ops.intelligence_aggregation.timezone.now",return_value=self.fixed):
            first=scheduled_capture()
            second=scheduled_capture()
        self.assertIn(first["status"],("partial","succeeded"))
        self.assertEqual(second["status"],"duplicate")
        self.assertEqual(MetricAggregationRun.objects.count(),1)

    def test_worker_failure_preserves_prior_publication(self):
        with patch("apps.internal_ops.intelligence_aggregation.timezone.now",return_value=self.fixed):
            scheduled_capture()
        count=MetricSnapshot.objects.count()
        with patch("apps.internal_ops.intelligence_aggregation.timezone.now",return_value=self.fixed+timedelta(minutes=15)), patch(
                "apps.internal_ops.intelligence_snapshots._financial_readings",side_effect=RuntimeError("synthetic")):
            with self.assertRaises(RuntimeError):
                scheduled_capture()
        self.assertEqual(MetricSnapshot.objects.count(),count)
        self.assertEqual(MetricAggregationLease.objects.get(key="executive").last_error_code,"capture_failed")
        self.assertTrue(MetricAggregationRun.objects.filter(status="failed").exists())

    def test_concurrent_worker_slot(self):
        barrier=Barrier(2)
        def run():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return scheduled_capture()["status"]
            finally:
                connections.close_all()
        with patch("apps.internal_ops.intelligence_aggregation.timezone.now",return_value=self.fixed):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:run(),range(2)))
        self.assertEqual(sum(s in ("partial","succeeded") for s in results),1)
        self.assertTrue(any(s in ("duplicate","contention") for s in results))
        self.assertEqual(MetricAggregationRun.objects.count(),1)


    def test_worker_retries_failed_slot_and_clears_error(self):
        with patch("apps.internal_ops.intelligence_aggregation.timezone.now",return_value=self.fixed):
            with patch("apps.internal_ops.intelligence_snapshots._financial_readings",side_effect=RuntimeError("synthetic")):
                with self.assertRaises(RuntimeError):
                    scheduled_capture()
            lease=MetricAggregationLease.objects.get(key="executive")
            self.assertIsNone(lease.last_slot)
            self.assertEqual(lease.last_error_code,"capture_failed")
            result=scheduled_capture()
            self.assertIn(result["status"],("partial","succeeded"))
            self.assertEqual(scheduled_capture()["status"],"duplicate")
        lease.refresh_from_db()
        self.assertEqual(lease.last_error_code,"")
        self.assertIsNotNone(lease.last_success_at)
        self.assertEqual(MetricAggregationRun.objects.filter(status="failed").count(),1)
        self.assertEqual(MetricAggregationRun.objects.filter(status__in=("partial","succeeded")).count(),1)

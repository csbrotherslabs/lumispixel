from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import reliability_history as history
from .intelligence_contracts import Period, REGISTRY
from .intelligence_history import summarize
from .intelligence_snapshots import sync_registry, _publish
from .models import (HealthObservation, MonitoringRun, SystemHealthRollup, SystemAlert,
    SystemIncident, IncidentEvent, MetricAggregationRun, MetricSnapshot)
from .test_iw11_incidents import employee


class ReliabilityTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(email="history-admin@example.invalid",password="test")
        self.end = history.day(timezone.now())
        self.start = self.end-timedelta(days=1)

    def observation(self, key, stamp, status, latency=None, metrics=None, source=None):
        from .monitoring_contracts import registry
        contract = next(c for c in registry() if c.key == key)
        run = MonitoringRun.objects.create(key=str(uuid4()), kind="external", status="succeeded",
            requested_at=stamp, finished_at=stamp)
        return HealthObservation.objects.create(run=run,dependency=key,contract_version=contract.version,
            observed_at=stamp,source_observed_at=source,status=status,latency_ms=latency,metrics=metrics or {})

    def test_availability_deduplication_coverage_and_late_evidence(self):
        key = history.PUBLIC
        stamp = self.start+timedelta(hours=23)
        self.observation(key,stamp,"healthy",10)
        self.observation(key,stamp+timedelta(seconds=20),"unhealthy",30)
        self.observation(key,stamp+timedelta(minutes=1),"healthy",20)
        self.observation(key,stamp+timedelta(minutes=2),"unavailable")
        history.capture(now=self.end+timedelta(minutes=5))
        data=SystemHealthRollup.objects.get(dependency=key,grain="day",period_start=self.start).summary
        self.assertEqual((data["healthy"],data["failed"],data["unknown"]),(1,1,1))
        readings={r.key:r.value for r in history.executive_readings(None,Period(self.start,self.end),now=self.end)}
        self.assertEqual(readings["system.public_availability"],50)
        self.assertEqual(readings["system.public_coverage"],Decimal(2)*100/1440)
        self.assertEqual(history.capture(now=self.end+timedelta(minutes=6))["status"],"duplicate")
        self.observation(key,stamp+timedelta(minutes=3),"healthy",40)
        history.capture(now=self.end+timedelta(minutes=20))
        self.assertEqual(SystemHealthRollup.objects.get(dependency=key,grain="day",period_start=self.start).summary["healthy"],2)

    def test_capacity_sufficient_statistics_and_duplicate_source(self):
        key="platform.host_cpu"
        stamp=self.start+timedelta(hours=22)
        self.observation(key,stamp,"observed",metrics={"busy_basis_points":2000},source=stamp)
        self.observation(key,stamp+timedelta(minutes=1),"observed",metrics={"busy_basis_points":2000},source=stamp)
        self.observation(key,stamp+timedelta(hours=1),"observed",metrics={"busy_basis_points":8000})
        history.capture(now=self.end+timedelta(minutes=5))
        summary=SystemHealthRollup.objects.get(dependency=key,grain="day",period_start=self.start).summary
        self.assertEqual((summary["capacity_count"],summary["capacity_sum_bp"],summary["capacity_max_bp"]),(2,10000,8000))
        self.assertIsNone(history.capacity_bp("platform.redis_memory",{"used_bytes":20}))

    def test_missing_history_and_authorization(self):
        data={r.key:r.value for r in history.executive_readings(None,Period(self.start,self.end))}
        self.assertIsNone(data["system.public_availability"])
        self.assertIsNone(data["system.incident_count"])
        self.assertIsNone(data["system.dependency_health"])
        engineer,profile=employee("engineering","history-engineer")
        support,_=employee("customer-support","history-support")
        self.assertTrue(all(r.value is None for r in history.executive_readings(engineer,Period(self.start,self.end))))
        self.client.force_login(support)
        self.assertEqual(self.client.get(reverse("internal_ops:system_reliability")).status_code,403)
        self.client.force_login(engineer)
        response=self.client.get(reverse("internal_ops:system_reliability"),{"days":"7"})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,"Unavailable")
        self.assertEqual(self.client.get(reverse("internal_ops:system_reliability"),{"days":"1000"}).status_code,404)

    def test_incident_event_cohorts_and_recurrence(self):
        stamp=self.start+timedelta(hours=23)
        alert=SystemAlert.objects.create(key="platform.database",component="Database",title="Test",message="Test")
        item=SystemIncident.objects.create(dependency=alert.key,alert=alert,severity="sev2",status="closed",
            detected_at=stamp,response_started_at=stamp,first_failure_at=stamp-timedelta(seconds=20),
            closed_at=stamp+timedelta(minutes=10))
        for kind,offset in (("detected",0),("acknowledge",30),("recovery_verified",120),("resolve",300),("close",600)):
            IncidentEvent.objects.create(incident=item,kind=kind,created_at=stamp+timedelta(seconds=offset))
        second=SystemIncident.objects.create(dependency=alert.key,alert=alert,severity="sev2",
            detected_at=stamp+timedelta(minutes=20),response_started_at=stamp+timedelta(minutes=20),
            first_failure_at=stamp+timedelta(minutes=20))
        IncidentEvent.objects.create(incident=second,kind="detected",created_at=second.detected_at)
        result,observed=history.incident_day(self.start)
        self.assertTrue(observed)
        self.assertEqual((result["incident_count"],result["recurrences"]),(2,1))
        self.assertEqual((result["mttd_count"],result["mttd_sum_ms"]),(2,20000))
        self.assertEqual((result["mtta_count"],result["mtta_sum_ms"]),(1,30000))
        self.assertEqual((result["mttr_count"],result["mttr_sum_ms"]),(1,120000))

    def test_iw5_weighted_summary_and_version(self):
        definitions=sync_registry()
        self.assertEqual(REGISTRY["system.dependency_health"].version,2)
        for offset,good,total in ((2,1,2),(1,9,10)):
            start=self.end-timedelta(days=offset)
            period=Period(start,start+timedelta(days=1))
            summary=history.empty()
            summary.update(samples=total,healthy=good,failed=total-good)
            SystemHealthRollup.objects.create(dependency=history.PUBLIC,grain="day",period_start=start,
                calculated_at=timezone.now(),summary=summary)
            run=MetricAggregationRun.objects.create(requested_start=start,requested_end=period.end,
                status="succeeded",finished_at=timezone.now())
            readings=[r for r in history.executive_readings(None,period) if r.key.startswith("system.public_")]
            _publish(run,definitions,readings,period,timezone.now())
        result=summarize(self.admin,"system.public_availability",Period(self.end-timedelta(days=2),self.end))
        self.assertEqual(result["value"],Decimal("83.333333"))
        self.assertEqual(summarize(self.admin,"system.public_coverage",Period(self.end-timedelta(days=2),self.end))["value"],Decimal("0.416667"))

    def test_retention_and_disabled_worker(self):
        now=timezone.now()
        for grain,age in (("hour",91),("hour",89),("day",731),("day",729)):
            SystemHealthRollup.objects.create(dependency=history.PUBLIC,grain=grain,
                period_start=history.day(now)-timedelta(days=age),calculated_at=now,summary=history.empty())
        self.assertEqual(history.prune_rollups(now),2)
        self.assertEqual(SystemHealthRollup.objects.count(),2)
        from .tasks import aggregate_system_reliability
        with override_settings(IW11_RELIABILITY_ENABLED=False), self.assertNumQueries(0):
            self.assertEqual(aggregate_system_reliability.run(),{"status":"disabled"})

"""Synthetic PostgreSQL scale gate; explicitly invoked, not default test discovery."""
import json
import math
from datetime import timedelta
from statistics import median
from time import perf_counter

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from .iw3_fixtures import assert_test_database
from .models import MonitoringRun, HealthObservation, SystemAlert, SystemIncident, SystemHealthRollup, DependencyHealthState, IncidentEvent
from .monitoring_contracts import registry
from .reliability_history import capture, hour


@override_settings(IW11_MONITORING_ENABLED=False)
class EnterpriseScaleAcceptance(TestCase):
    def test_enterprise_read_and_aggregation_budget(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        now=hour(timezone.now())-timedelta(hours=1)+timedelta(minutes=5)
        keys=[c.key for c in registry() if c.version==1]
        # At least one million observations, spread across minute-sized runs;
        # the latest 26h slice contains realistic registry-sized samples.
        count=math.ceil(1_000_000/len(keys))
        quote=connection.ops.quote_name
        run_table=quote(MonitoringRun._meta.db_table)
        obs_table=quote(HealthObservation._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(f"""INSERT INTO {run_table}
                (key,kind,status,requested_at,started_at,finished_at,error_code,evidence_digest)
                SELECT 'scale:'||i,'scheduled','succeeded',%s-i*interval '1 minute',
                    %s-i*interval '1 minute',%s-i*interval '1 minute','',''
                FROM generate_series(1,%s) AS s(i)""",[now,now,now,count])
            cursor.execute(f"""INSERT INTO {obs_table}
                (run_id,dependency,contract_version,observed_at,status,latency_ms,source_observed_at,metrics,reason)
                SELECT r.key,k,1,r.requested_at,'healthy',5,NULL,'{{}}'::jsonb,''
                FROM {run_table} r CROSS JOIN unnest(%s::text[]) AS keys(k)
                WHERE r.key LIKE 'scale:%%'""",[keys])
            cursor.execute(f"ANALYZE {run_table}")
            cursor.execute(f"ANALYZE {obs_table}")
        self.assertGreaterEqual(HealthObservation.objects.count(),1_000_000)
        latest = HealthObservation.objects.filter(run_id="scale:1")
        DependencyHealthState.objects.bulk_create([DependencyHealthState(dependency=o.dependency,observation=o) for o in latest])
        SystemAlert.objects.bulk_create([SystemAlert(key=f"platform.scale.{i}",component="Synthetic",
            title="Synthetic",message="Synthetic",severity="warning",status="resolved" if i>=100 else "open")
            for i in range(10000)],batch_size=500)
        alert=SystemAlert.objects.create(key="platform.database",component="Database",title="Synthetic",message="Synthetic")
        historical = SystemIncident.objects.bulk_create([SystemIncident(dependency=alert.key,alert=alert,severity="sev2",
            status="closed",detected_at=now-timedelta(days=2,minutes=i),
            response_started_at=now-timedelta(days=2,minutes=i),first_failure_at=now-timedelta(days=2,minutes=i+1),
            closed_at=now-timedelta(days=2,minutes=i-1)) for i in range(10000)],batch_size=500)
        IncidentEvent.objects.bulk_create([IncidentEvent(incident=i,kind="detected",created_at=i.detected_at) for i in historical],batch_size=500)
        incident=SystemIncident.objects.create(dependency=alert.key,alert=alert,severity="sev2",
            detected_at=now,response_started_at=now,first_failure_at=now)
        IncidentEvent.objects.create(incident=incident,kind="detected",created_at=incident.detected_at)
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE "+quote(IncidentEvent._meta.db_table))
            cursor.execute("ANALYZE "+quote(SystemAlert._meta.db_table))
            cursor.execute("ANALYZE "+quote(SystemIncident._meta.db_table))
        started=perf_counter()
        result=capture(now=now)
        duration=perf_counter()-started
        self.assertEqual(result["status"],"succeeded")
        self.assertTrue(SystemHealthRollup.objects.exists())
        print("IW11_SCALE "+json.dumps({"capture_seconds":round(duration,3),"observations":HealthObservation.objects.count(),
            "alerts":10001,"incidents":10001,"hourly_changed":result["hourly_changed"]}),flush=True)
        with self.subTest(gate="rollup_capture"):
            self.assertLess(duration,15,"Rollup capture exceeded 15s target")
        admin=get_user_model().objects.create_superuser(email="iw11-scale@example.invalid",password="test")
        self.client.force_login(admin)
        root=reverse("internal_ops:system")
        routes=[("overview",root,300),("infrastructure",root+"?section=infrastructure",400),
            ("workers",root+"?section=workers",400),("incidents",reverse("internal_ops:system_incidents"),500),
            ("detail",reverse("internal_ops:system_incident_detail",args=[incident.pk]),300),
            ("history",reverse("internal_ops:system_reliability")+"?days=90",750),
            ("evidence",root+"?section=evidence",400)]
        for name,url,target in routes:
            for _ in range(2):
                self.assertEqual(self.client.get(url).status_code,200)
            timings,queries=[],[]
            for _ in range(10):
                start=perf_counter()
                with CaptureQueriesContext(connection) as captured:
                    response=self.client.get(url)
                timings.append((perf_counter()-start)*1000)
                queries.append(len(captured))
                self.assertEqual(response.status_code,200)
                self.assertFalse(any(obs_table in q["sql"] and "JOIN" not in q["sql"].upper() for q in captured.captured_queries),
                    "Request must not scan raw observation history")
            p95=sorted(timings)[math.ceil(len(timings)*.95)-1]
            print("IW11_SCALE "+json.dumps({"page":name,"samples":len(timings),
                "p50_ms":round(median(timings),2),"p95_ms":round(p95,2),"max_queries":max(queries),
                "target_ms":target}),flush=True)
            with self.subTest(page=name):
                self.assertLessEqual(max(queries),20 if name=="detail" else 12 if name=="overview" else 20)
                self.assertLessEqual(p95,target,name+" exceeded p95 target")

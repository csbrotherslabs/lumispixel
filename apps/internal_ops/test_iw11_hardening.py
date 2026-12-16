from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction, connections
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from . import external_monitoring as ingress, incident_engine as incidents, monitoring_engine as engine
from .monitoring_db import database_budget
from .monitoring_contracts import registry
from .models import (ExternalEvidenceQuota, MonitoringRun, HealthObservation,
    DependencyHealthState, SystemIncident, EmployeeProfile, MonitoringAlertState)
from .test_iw11_incidents import employee, sample
from .test_iw11_external_monitoring import SECRET


class HardeningTests(TestCase):
    def setUp(self):
        self.admin=get_user_model().objects.create_superuser(email="iw11-hardening@example.invalid",password="test")

    @override_settings(GALLERY_STORAGE_ENVIRONMENT="dev", IW11_EXTERNAL_AVAILABILITY_SECRET=SECRET)
    def test_source_quota_replay_and_rollback(self):
        now=timezone.now()
        contract=next(c for c in registry() if c.key=="platform.public_live")
        rows=[(contract,"healthy",1,{},"")]
        with patch.object(ingress,"MAX_NEW_EVENTS_PER_MINUTE",2):
            first=uuid4()
            self.assertEqual(ingress.store("availability",first,now,rows,"a"*64,now),"accepted")
            self.assertEqual(ingress.store("availability",first,now,rows,"a"*64,now),"duplicate")
            self.assertEqual(ingress.store("availability",first,now,rows,"b"*64,now),"conflict")
            self.assertEqual(ingress.store("availability",uuid4(),now,rows,"b"*64,now),"accepted")
            self.assertEqual(ingress.store("availability",uuid4(),now,rows,"c"*64,now),"rate_limited")
            self.assertEqual(HealthObservation.objects.count(),2)
            next_minute=now+timedelta(minutes=1)
            with patch.object(incidents,"evaluate",side_effect=DatabaseError("private credential")):
                with self.assertRaises(DatabaseError):
                    ingress.store("availability",uuid4(),next_minute,rows,"d"*64,next_minute)
            self.assertEqual(ExternalEvidenceQuota.objects.get(pk="availability").accepted,2)
            self.assertEqual(MonitoringRun.objects.count(),2)
            self.assertEqual(ingress.store("availability",uuid4(),next_minute,rows,"e"*64,next_minute),"accepted")

    @override_settings(IW11_APPLICATION_PROBE_PORT=8080)
    def test_revoked_employee_and_unevaluated_recovery_are_rejected(self):
        key="platform.application_http"
        now=timezone.now()-timedelta(seconds=20)
        sample(key,"unhealthy",now)
        sample(key,"unhealthy",now+timedelta(seconds=1))
        item=SystemIncident.objects.get(dependency=key)
        user,profile=employee("engineering","hardening-engineer")
        EmployeeProfile.objects.filter(pk=profile.pk).update(status=EmployeeProfile.Status.SUSPENDED)
        from django.http import Http404
        with self.assertRaises((PermissionDenied,Http404)):
            incidents.transition(user,profile,item.pk,"acknowledge")
        item.refresh_from_db()
        self.assertEqual(item.status,"detected")
        sample(key,"healthy",now+timedelta(seconds=2))
        sample(key,"healthy",now+timedelta(seconds=3))
        latest=DependencyHealthState.objects.get(pk=key).observation
        run=engine.request_run("command",key="unevaluated-evidence")
        newer=HealthObservation.objects.create(run=run,dependency=key,contract_version=latest.contract_version,
            status="healthy",observed_at=now+timedelta(seconds=4),latency_ms=1)
        DependencyHealthState.objects.filter(pk=key).update(observation=newer)
        with self.assertRaises(ValueError):
            incidents.transition(self.admin,None,item.pk,"resolve")
        incidents.reconcile_latest()
        incidents.transition(self.admin,None,item.pk,"resolve")
        item.refresh_from_db()
        self.assertEqual(item.status,"resolved")

    def test_postgres_budget_restores_previous_settings(self):
        if connection.vendor != "postgresql":
            return
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('statement_timeout'),current_setting('lock_timeout')")
            previous=cursor.fetchone()
            with database_budget(statement_ms=2500,lock_ms=1200):
                cursor.execute("SELECT current_setting('statement_timeout'),current_setting('lock_timeout')")
                self.assertEqual(cursor.fetchone(),("2500ms","1200ms"))
            cursor.execute("SELECT current_setting('statement_timeout'),current_setting('lock_timeout')")
            self.assertEqual(cursor.fetchone(),previous)

    def test_invalid_sections_and_read_only_routes(self):
        self.client.force_login(self.admin)
        root=reverse("internal_ops:system")
        self.assertEqual(self.client.get(root,{"section":"../../private"}).status_code,404)
        for name in ("system_incidents","system_reliability"):
            response=self.client.post(reverse("internal_ops:"+name),{"action":"run_checks"})
            self.assertEqual(response.status_code,405)
        self.assertFalse(MonitoringRun.objects.exists())


    @override_settings(GALLERY_STORAGE_ENVIRONMENT="dev", IW11_EXTERNAL_AVAILABILITY_SECRET=SECRET)
    def test_http_ingress_throttle_and_generic_database_failure(self):
        import hashlib, hmac, json
        def submit():
            now=timezone.now()
            body=json.dumps({"version":1,"environment":"dev","source":"availability","event_id":str(uuid4()),
                "observed_at":int(now.timestamp()),"readings":[{"key":"platform.public_live",
                "status":"healthy","latency_ms":1,"metrics":{},"reason":""}]}).encode()
            sent=str(int(now.timestamp()))
            signature=hmac.new(SECRET.encode(),b"availability\n"+sent.encode()+b"\n"+body,hashlib.sha256).hexdigest()
            return self.client.post(reverse("iw11_external_evidence"),body,content_type="application/json",secure=True,
                HTTP_X_IW11_SOURCE="availability",HTTP_X_IW11_TIMESTAMP=sent,HTTP_X_IW11_SIGNATURE=signature)
        with patch.object(ingress,"MAX_NEW_EVENTS_PER_MINUTE",0):
            response=submit()
            self.assertEqual(response.status_code,429)
            self.assertEqual(response["Retry-After"],"60")
        with patch.object(ingress,"store",side_effect=DatabaseError("private database endpoint")):
            response=submit()
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.json(),{"status":"unavailable"})
            self.assertNotContains(response,"private",status_code=503)
        self.assertFalse(HealthObservation.objects.exists())


@skipUnlessDBFeature("has_select_for_update")
@override_settings(GALLERY_STORAGE_ENVIRONMENT="dev", IW11_EXTERNAL_AVAILABILITY_SECRET=SECRET)
class IngressConcurrencyTests(TransactionTestCase):
    def test_concurrent_source_admission_is_atomic(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        contract=next(c for c in registry() if c.key=="platform.public_live")
        stamp=timezone.now()
        event_id=uuid4()
        barrier=Barrier(2,timeout=10)
        def submit():
            try:
                barrier.wait()
                return ingress.store("availability",event_id,stamp,[(contract,"healthy",1,{},"")],"a"*64,stamp)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(submit) for _ in range(2)]
            results=[future.result(timeout=20) for future in futures]
        self.assertCountEqual(results,["accepted","duplicate"])
        self.assertEqual(ExternalEvidenceQuota.objects.get(pk="availability").accepted,1)
        self.assertEqual(HealthObservation.objects.count(),1)

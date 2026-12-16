from datetime import timedelta
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Notification
from . import incident_engine as incidents, monitoring_engine as engine
from .incident_policies import POLICIES, classify
from .monitoring_contracts import registry
from .models import (Department, InternalRole, EmployeeProfile, SystemIncident, IncidentEvent,
    IncidentNotification, MonitoringAlertState, HealthObservation, SystemAlert)


def contract(key):
    return next(c for c in registry() if c.key == key)


def sample(key, status, stamp, metrics=None):
    run = engine.request_run("command", key="test:"+str(timezone.now().timestamp())+":"+key[-15:])
    c = contract(key)
    engine.publish(run.pk, engine.claim(run.pk), [(c, stamp, status,
        1 if status in ("healthy","unhealthy") else None, "", metrics or {}, None)])
    return HealthObservation.objects.get(run=run)


def employee(department, name):
    user = get_user_model().objects.create_user(email=name+"@example.invalid", password="test-pass-123",
        account_status=get_user_model().AccountStatus.ACTIVE, email_verified=True)
    dept, _ = Department.objects.get_or_create(code=department, defaults={"name":department})
    role = InternalRole.objects.create(name=name, code=name, department=dept)
    profile = EmployeeProfile.objects.create(user=user, department=dept, role=role, employee_id=name, status="active")
    return user, profile


@override_settings(IW11_APPLICATION_PROBE_PORT=8080, IW11_MONITORING_ENABLED=False, IW11_MONITOR_RETENTION_DAYS=30)
class IncidentGovernanceTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(email="incident-admin@example.invalid", password="test-pass-123")
        self.key = "platform.application_http"
        self.now = timezone.now()-timedelta(seconds=20)

    def opened(self):
        sample(self.key,"unhealthy",self.now)
        sample(self.key,"unhealthy",self.now+timedelta(seconds=1))
        return SystemIncident.objects.get(dependency=self.key)

    def test_distinct_consecutive_samples_and_verified_recovery(self):
        first = sample(self.key,"unhealthy",self.now)
        incidents.evaluate(contract(self.key), first)
        self.assertFalse(SystemIncident.objects.exists())
        sample(self.key,"unavailable",self.now+timedelta(seconds=1))
        sample(self.key,"unhealthy",self.now+timedelta(seconds=2))
        self.assertFalse(SystemIncident.objects.exists())
        sample(self.key,"unhealthy",self.now+timedelta(seconds=3))
        item = SystemIncident.objects.get()
        self.assertEqual(item.status,"detected")
        self.assertEqual(item.severity,"sev2")
        with self.assertRaises(ValueError):
            incidents.transition(self.admin,None,item.pk,"resolve")
        sample(self.key,"healthy",self.now+timedelta(seconds=4))
        item.refresh_from_db()
        self.assertEqual(item.status,"detected")
        sample(self.key,"healthy",self.now+timedelta(seconds=5))
        item.refresh_from_db()
        self.assertEqual(item.status,"recovery_verification")
        incidents.transition(self.admin,None,item.pk,"resolve")
        incidents.transition(self.admin,None,item.pk,"close")
        sample(self.key,"unhealthy",self.now+timedelta(seconds=6))
        sample(self.key,"unhealthy",self.now+timedelta(seconds=7))
        self.assertEqual(SystemIncident.objects.count(),2)
        self.assertEqual(SystemAlert.objects.filter(key=self.key).count(),1)

    def test_unknown_does_not_allow_resolve_or_close(self):
        item = self.opened()
        for i in (2,3):
            sample(self.key,"healthy",self.now+timedelta(seconds=i))
        sample(self.key,"unavailable",self.now+timedelta(seconds=4))
        with self.assertRaises(ValueError):
            incidents.transition(self.admin,None,item.pk,"resolve")

    def test_acknowledge_assignment_audit_and_scope(self):
        item = self.opened()
        engineer, profile = employee("engineering","incident-engineer")
        support, other = employee("customer-support","incident-support")
        self.client.force_login(support)
        url = reverse("internal_ops:system_incident_detail",args=[item.pk])
        self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.post(url,{"action":"acknowledge"}).status_code,403)
        self.client.force_login(engineer)
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(self.client.post(url,{"action":"acknowledge"}).status_code,302)
        item.refresh_from_db()
        self.assertEqual(item.status,"acknowledged")
        item.alert.refresh_from_db()
        self.assertEqual(item.alert.status,"acknowledged")
        with self.assertRaises(ValueError):
            incidents.transition(engineer,profile,item.pk,"assign",other.pk)
        incidents.transition(engineer,profile,item.pk,"assign",profile.pk)
        self.assertEqual(IncidentEvent.objects.filter(incident=item,kind="assign").count(),1)
        from .audit_permissions import visible_audit_events
        from .models import InternalAuditEvent
        rows = InternalAuditEvent.objects.filter(action="internal.system.incident.assign")
        self.assertEqual(visible_audit_events(engineer,rows).count(),1)
        self.assertEqual(visible_audit_events(support,rows).count(),0)
        # The legacy alert action cannot bypass evidence-gated recovery.
        self.client.post(reverse("internal_ops:system_alert_action",args=[item.alert_id]),{"action":"resolve"})
        item.alert.refresh_from_db()
        self.assertEqual(item.alert.status,"acknowledged")

    def test_maintenance_defers_and_dispatches_once(self):
        engineer, profile = employee("engineering","incident-notice")
        item = self.opened()
        start = timezone.now()+timedelta(seconds=1)
        end = start+timedelta(minutes=20)
        window = incidents.create_maintenance(self.admin,None,self.key,start,end,"planned_change")
        with self.assertRaises(ValueError):
            incidents.create_maintenance(self.admin,None,self.key,start+timedelta(seconds=1),end,"investigation")
        incidents.dispatch_notices(now=start+timedelta(seconds=1))
        notice = IncidentNotification.objects.get(incident=item,kind="detected")
        self.assertEqual(notice.due_at,end)
        self.assertFalse(Notification.objects.filter(recipient=engineer).exists())
        incidents.cancel_maintenance(self.admin,None,window.pk)
        incidents.dispatch_notices(now=start+timedelta(seconds=2))
        incidents.dispatch_notices(now=start+timedelta(seconds=3))
        self.assertEqual(Notification.objects.filter(recipient=engineer).count(),1)
        notice.refresh_from_db()
        self.assertEqual(notice.status,"sent")

    def test_escalation_idempotent_and_no_repeat_after_acknowledge(self):
        item = self.opened()
        future = timezone.now()+timedelta(minutes=16)
        incidents.escalate(future)
        incidents.escalate(future)
        self.assertEqual(item.events.filter(kind="escalated").count(),1)
        incidents.transition(self.admin,None,item.pk,"acknowledge")
        incidents.escalate(future+timedelta(minutes=20))
        self.assertEqual(item.events.filter(kind="escalated").count(),1)

    def test_capacity_hysteresis_and_unknown_denominator(self):
        p = POLICIES["platform.redis_memory"]
        self.assertEqual(classify(p,"observed",{"used_bytes":100}),"unknown")
        self.assertEqual(classify(p,"observed",{"used_bytes":90,"limit_bytes":100}),"failure")
        self.assertEqual(classify(p,"observed",{"used_bytes":85,"limit_bytes":100}),"neutral")
        self.assertEqual(classify(p,"observed",{"used_bytes":80,"limit_bytes":100}),"recovery")

    def test_incident_linked_evidence_retained(self):
        item = self.opened()
        evidence = item.events.get(kind="detected").evidence_id
        sample(self.key,"healthy",self.now+timedelta(seconds=2))
        HealthObservation.objects.filter(pk=evidence).update(observed_at=timezone.now()-timedelta(days=40))
        engine.prune()
        self.assertTrue(HealthObservation.objects.filter(pk=evidence).exists())


@skipUnlessDBFeature("has_select_for_update")
class IncidentConcurrencyTests(TransactionTestCase):
    def test_concurrent_policy_evaluation_deduplicates_incident(self):
        c = contract("platform.database")
        stamp = timezone.now()-timedelta(seconds=1)
        run = engine.request_run("command",key="incident-race")
        observation = HealthObservation.objects.create(run=run,dependency=c.key,contract_version=c.version,
            observed_at=stamp,status="unhealthy",latency_ms=1)
        barrier = Barrier(2,timeout=10)
        def worker():
            try:
                barrier.wait()
                incidents.evaluate(c,observation)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            for future in futures:
                future.result(timeout=30)
        self.assertEqual(SystemIncident.objects.filter(dependency=c.key).count(),1)
        self.assertEqual(IncidentNotification.objects.count(),1)

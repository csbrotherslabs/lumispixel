"""Batch D: real operational snapshots, scoped IW13 reads and persisted worker evidence."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from .access import Capability
from .intelligence_contracts import Period, REGISTRY
from .intelligence_history import summarize
from .iw13_access import case_stats, visible_cases
from .iw13_services import assign_case, open_case, request_remediation
from .models import (Department, EmployeeProfile, InternalRole, MetricDefinition,
    MetricAggregationRun, MetricSnapshot, MonitoringRun, HealthObservation, DependencyHealthState)
from .reporting.permissions import authorize_report, catalog
from .reporting.preview import preview
from .reporting.projections import evidence
from .reporting.registry import REPORTS
from .reporting.services import request_report
from .test_iw15_business import window

User = get_user_model()
DAY = timedelta(days=1)


@override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True, IW11_QUEUE_OBSERVATION_ENABLED=True,
                   IW10_WORKER_OBSERVATION_ENABLED=True)
class OperationalReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw15d-admin@example.test")
        for i, (name, code) in enumerate((("investigator","trust-safety"),("other","trust-safety"),
                ("executive","executive"),("engineering","engineering"),("support","customer-support"),
                ("finance","finance"))):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW15D {i}", code=f"iw15d-{i}", department=department)
            actor = User.objects.create_user(email=f"iw15d-{i}@example.test", email_verified=True,
                                            account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=actor, department=department, role=role,
                                           employee_id=f"IW15D-{i}", status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, name, actor)

    def write(self, start, values, *, stale=False, run=None):
        end = start + DAY
        stamp = end-timedelta(minutes=5)
        run = run or MetricAggregationRun.objects.create(requested_start=start, requested_end=end,
                  status="succeeded", finished_at=stamp)
        for key, value in values.items():
            contract = REGISTRY[key]
            definition, _ = MetricDefinition.objects.get_or_create(key=key, version=contract.version,
                                                                   defaults=contract.metadata())
            MetricSnapshot.objects.create(definition=definition, run=run, period_start=start, period_end=end,
                dimension="", value=value, calculated_at=stamp, status="measured" if value is not None
                else "unavailable", refresh_failed_at=stamp if stale else None)
        return run

    def metrics(self, key, p, actor=None):
        return {m.key:m for m in preview(actor or self.admin, key, p).metrics}

    def current(self, actor, key, p=None):
        return {m.key:m for m in preview(actor,key,p or window(1)).current_evidence}

    def test_registry_and_catalog_source_boundaries(self):
        self.assertEqual(len(REPORTS),32)
        self.assertTrue(all(d.available for d in REPORTS.values()))
        self.assertEqual(len(catalog(self.admin)),32)
        self.assertIn("OP03",{r.key for r in catalog(self.engineering)})
        self.assertIn("OP06",{r.key for r in catalog(self.support)})
        self.assertIn("TS01",{r.key for r in catalog(self.investigator)})
        self.assertIn("TS05",{r.key for r in catalog(self.executive)})
        for actor,key in ((self.executive,"TS01"),(self.support,"TS02"),(self.investigator,"OP05"),
                          (self.engineering,"OP05"),(self.engineering,"OP04"),(self.support,"OP03"),
                          (self.finance,"OP06"),(self.engineering,"TS05")):
            with self.subTest(key=key), self.assertRaises(PermissionDenied):
                preview(actor,key,window(1))
        with self.assertRaises(ValidationError):
            preview(self.admin,"OP05",window(1),currency="USD")

    def test_reliability_uses_weighted_evidence_and_coverage(self):
        p=window(2)
        for i,(healthy,observed) in enumerate(((10,20),(80,80))):
            self.write(p.start+i*DAY,{"system.public_healthy_minutes":healthy,
                "system.public_observed_minutes":observed,"system.public_expected_minutes":1440})
        metrics=self.metrics("OP01",p,self.executive)
        m=metrics["system.public_availability"]
        self.assertEqual(m.current.value,90)
        self.assertEqual(m.current.value,summarize(self.admin,m.key,p)["value"])
        self.assertEqual([r.observation.value for r in m.trend],[50,100])
        self.assertEqual(metrics["system.public_coverage"].current.value,Decimal("3.472222"))

    def test_incident_stocks_and_event_timing_remain_distinct(self):
        p=window(2)
        self.write(p.start,{"system.active_incidents":7,"system.incident_count":2,
                            "system.mttr_total_seconds":60,"system.mttr_count":2})
        self.write(p.start+DAY,{"system.active_incidents":3,"system.incident_count":1,
                               "system.mttr_total_seconds":120,"system.mttr_count":1})
        m=self.metrics("OP02",p)
        self.assertEqual(m["system.active_incidents"].current.value,3)
        self.assertEqual(m["system.incident_count"].current.value,3)
        self.assertEqual(m["system.mttr_seconds"].current.value,60)
        self.assertIsNone(m["system.mtta_seconds"].current.value)

    def test_automation_weighted_attempts_not_job_counts(self):
        p=window(2)
        self.write(p.start,{"automation.platform_attempt_succeeded":1,"automation.platform_attempt_ends":2,
                           "automation.platform_running":3})
        self.write(p.start+DAY,{"automation.platform_attempt_succeeded":8,"automation.platform_attempt_ends":8,
                                "automation.platform_running":1})
        m=self.metrics("OP04",p)
        self.assertEqual(m["automation.platform_attempt_success_rate"].current.value,90)
        self.assertEqual(m["automation.platform_running"].current.value,1)
        self.assertIsNone(m["automation.failed"].current.value)

    def test_email_provider_delivery_ratio_and_missing(self):
        p=window(2)
        self.write(p.start,{"email.provider_accepted":2,"email.provider_delivered":1,"email.accepted":5})
        self.write(p.start+DAY,{"email.provider_accepted":8,"email.provider_delivered":8,"email.accepted":20})
        m=self.metrics("OP05",p)
        self.assertEqual(m["email.delivery_rate"].current.value,90)
        self.assertEqual(m["email.accepted"].current.value,25)
        self.assertIsNone(m["email.attempt_seconds"].current.value)

    def test_support_sla_cannot_be_inferred_and_response_is_weighted(self):
        p=window(1)
        self.write(p.start,{"support.sla_compliance":100,"support.response_total_seconds":24,
                            "support.response_count":2,"support.backlog":0})
        m=self.metrics("OP06",p,self.support)
        self.assertEqual(m["support.response_seconds"].current.value,12)
        self.assertEqual(m["support.backlog"].current.value,0)
        self.assertIsNone(m["support.sla_compliance"].current.value)
        self.assertTrue(all(row.value is None for row in evidence(self.support,"OP06",p)["daily"]
                            if row.key=="support.sla_compliance"))

    def test_exception_discovery_not_proof_of_resolution(self):
        p=window(1)
        self.write(p.start,{"automation.exceptions_active":5,"automation.exception_sources_expected":10,
                            "automation.exception_sources_complete":3},stale=True)
        m=self.metrics("OP07",p)
        self.assertEqual(m["automation.exceptions_active"].current.status,"stale")
        self.assertIsNone(m["automation.exceptions_active"].absolute_change)
        self.assertEqual(m["automation.exception_sources_complete"].current.value,3)
        self.assertIsNone(m["automation.exceptions_unavailable"].current.value)

    def observe(self,key,values,*,age=0,status="observed"):
        from .monitoring_contracts import registry
        contract=next(c for c in registry() if c.key==key)
        now=timezone.now()-timedelta(seconds=age)
        run=MonitoringRun.objects.create(key=str(uuid4()),kind="command",status="succeeded",
                                        requested_at=now,finished_at=now)
        obs=HealthObservation.objects.create(run=run,dependency=key,contract_version=contract.version,
                            observed_at=now,status=status,metrics=values)
        DependencyHealthState.objects.update_or_create(dependency=key,defaults={"observation":obs})

    def test_worker_read_is_persisted_safe_current_only(self):
        self.observe("platform.worker_responses",{"responding_workers":0,"private_worker_name":"secret"})
        self.observe("platform.queue_backlog",{"default_ready":3,"visual_ready":2,"private_queue":100})
        self.observe("platform.scheduler",{},status="healthy")
        with patch("apps.internal_ops.monitoring_engine._probe") as probe:
            r=preview(self.engineering,"OP03",window(1))
            probe.assert_not_called()
        m={x.key:x for x in r.current_evidence}
        self.assertEqual(m["responding_workers"].value,0)
        self.assertEqual(m["ready_messages"].value,5)
        self.assertEqual(m["dispatcher"].value,"Healthy")
        self.assertIsNone(m["queue_age"].value)
        self.assertNotIn("secret",repr(r))
        self.assertIsNone(r.previous_period)
        p=window(1)
        with patch("apps.internal_ops.monitoring_engine.latest_checks") as load:
            m=self.current(self.engineering,"OP03",Period(p.start-DAY,p.start))
            load.assert_not_called()
        self.assertTrue(all(row.status=="unavailable" for row in m.values()))

    def test_worker_stale_and_disabled_do_not_become_zero(self):
        self.observe("platform.worker_responses",{"responding_workers":4},age=360)
        row=self.current(self.engineering,"OP03")["responding_workers"]
        self.assertEqual(row.status,"stale")
        self.assertIsNone(row.value)
        with self.settings(IW10_WORKER_OBSERVATION_ENABLED=False):
            row=self.current(self.engineering,"OP03")["responding_workers"]
        self.assertEqual(row.status,"unavailable")
        self.assertIsNone(row.value)

    def test_governance_scoped_counts_parity_all_four_domains(self):
        for report,domain,kind in (("TS01","security","account"),("TS02","safety","copyright"),
                                   ("TS03","privacy","erasure"),("TS04","compliance","retention")):
            with self.subTest(report=report):
                own=open_case(self.investigator,domain,kind)
                foreign=open_case(self.other,domain,kind)
                if domain=="compliance":
                    from .iw13_governance import set_retention_hold
                    set_retention_hold(self.admin,foreign.pk,expected_revision=foreign.revision,active=True)
                r=preview(self.investigator,report,window(1))
                values={m.key:m.value for m in r.current_evidence}
                self.assertEqual(values,case_stats(visible_cases(self.investigator,domain),domain,
                                                   include_retention=domain=="compliance"))
                if domain=="compliance":
                    self.assertEqual(values["retention_reviews"],1)
                    self.assertEqual(values["recorded_hold_flags"],0)
                    self.assertEqual(self.current(self.admin,report)["recorded_hold_flags"].value,1)
                self.assertEqual(values["active"],1)
                self.assertEqual(values["unassigned"],0)
                self.assertNotIn(str(foreign.pk),repr(r))
                self.assertNotIn(str(own.pk),repr(r))
                self.assertEqual(self.current(self.admin,report)["active"].value,2)
                self.assertIsNone(r.previous_period)

    def test_reassignment_and_historical_governance_fail_closed(self):
        case=open_case(self.investigator,"security","account")
        self.assertEqual(self.current(self.investigator,"TS01")["active"].value,1)
        assign_case(self.admin,"security",case.pk,assignee_id=self.other.employee_profile.pk,expected_revision=case.revision)
        self.assertEqual(self.current(self.investigator,"TS01")["active"].value,0)
        self.assertEqual(self.current(self.other,"TS01")["active"].value,1)
        p=window(1)
        with patch("apps.internal_ops.iw13_access.case_stats") as load:
            m=self.current(self.other,"TS01",Period(p.start-DAY,p.start))
            load.assert_not_called()
        self.assertTrue(all(row.status=="unavailable" for row in m.values()))
        User.objects.filter(pk=self.other.pk).update(required_password_reset=True)
        with self.assertRaises(PermissionDenied):
            self.current(self.other,"TS01")

    def test_remediation_review_scope_and_no_generation_or_export(self):
        case=open_case(self.investigator,"security","account")
        action=request_remediation(self.investigator,"security",case.pk,kind="account_review",
                                   expected_revision=case.revision)
        self.assertEqual(self.current(self.investigator,"TS05")["pending"].value,1)
        self.assertEqual(self.current(self.other,"TS05")["pending"].value,0)
        r=preview(self.executive,"TS05",window(1))
        self.assertEqual(r.current_evidence[0].value,1)
        self.assertNotIn(str(action.pk),repr(r))
        self.assertNotIn(action.approval.reference,repr(r))
        for actor,key in ((self.investigator,"TS01"),(self.executive,"TS05"),(self.admin,"TS04")):
            for cap in (Capability.REPORTING_GENERATE,Capability.REPORTING_EXPORT):
                with self.assertRaises(PermissionDenied):
                    authorize_report(actor,key,cap)
            with self.assertRaises(PermissionDenied):
                request_report(actor,key,window(1),token=uuid4(),format="pdf")

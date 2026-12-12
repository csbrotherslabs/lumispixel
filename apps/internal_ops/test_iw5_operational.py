"""Focused operational intelligence acceptance; synthetic local data only."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User, PhotographerProfile
from apps.ai_engine.models import AIJob
from apps.billing.models import AIUsageAccount, AIUsagePeriod, AIUsageTransaction
from apps.galleries.models import Gallery
from apps.automation.models import AutomationJob
from apps.notifications.models import EmailDelivery
from .models import Department, InternalRole, EmployeeProfile, SupportTicket, SupportTicketComment, SystemAlert, ApprovalRequest
from .intelligence_contracts import Period, REGISTRY
from .intelligence_people import employee_readings, support_readings
from .intelligence_resources import ai_readings, storage_readings
from .intelligence_risk import system_readings, approval_readings, automation_readings, email_readings
from .intelligence_snapshots import capture, read_snapshot, _current_day


def vals(rows):
    return {(r.key, r.dimension): r.value for r in rows}


class OperationalIntelligenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw58-admin@example.com", password="test")
        cls.customer = User.objects.create_user(email="iw58-customer@example.com", password="test")
        cls.studio = PhotographerProfile.objects.create(user=cls.customer, slug="iw58-studio")
        cls.gallery = Gallery.objects.create(photographer=cls.studio, name="Test", slug="test", storage_used=100)
        cls.engineer, cls.engineer_profile = cls.staff("engineering")
        cls.support, cls.support_profile = cls.staff("customer-support")
        cls.finance, cls.finance_profile = cls.staff("finance")

    @classmethod
    def staff(cls, code):
        user = User.objects.create_user(email="iw58-"+code+"@example.com", password="test", account_status=User.AccountStatus.ACTIVE)
        dept, _ = Department.objects.get_or_create(code=code, defaults={"name":code})
        role = InternalRole.objects.create(name=code, code="iw58-"+code, department=dept)
        profile = EmployeeProfile.objects.create(user=user, employee_id="iw58-"+code, department=dept, role=role, status="active")
        return user, profile

    def setUp(self):
        self.now = timezone.now()
        self.period = Period(self.now-timedelta(days=1),self.now)

    def ticket(self, **kw):
        fields = dict(requester=self.customer, category="other", subject="Synthetic", description="Test")
        fields.update(kw)
        ticket = SupportTicket.objects.create(**fields)
        SupportTicket.objects.filter(pk=ticket.pk).update(created_at=self.now-timedelta(hours=2))
        return ticket

    def test_employee_eligibility_and_department_distribution(self):
        EmployeeProfile.objects.filter(pk=self.engineer_profile.pk).update(role=None)
        data=vals(employee_readings(self.admin))
        self.assertEqual(data["employee.active",""],3)
        self.assertEqual(data["employee.eligible",""],2)
        self.assertEqual(data["employee.assignment_exceptions",""],1)
        self.assertEqual(data["employee.by_department","department:"+str(self.support_profile.department_id)],1)
        with self.assertRaises(PermissionDenied):
            employee_readings(self.engineer)

    def test_support_scope_and_overdue(self):
        self.ticket(assignee=self.engineer_profile,queue=self.engineer_profile.department,due_at=self.now-timedelta(hours=1))
        self.ticket(priority="urgent")
        self.ticket(status="resolved")
        data=vals(support_readings(self.engineer,self.period))
        self.assertEqual(data["support.backlog",""],1)
        self.assertEqual(data["support.overdue",""],1)
        data=vals(support_readings(self.support,self.period))
        self.assertEqual(data["support.backlog",""],2)
        self.assertEqual(data["support.urgent_unassigned",""],1)
        self.assertIsNone(data["support.sla_compliance",""])

    def test_support_timing_excludes_customer_and_private_replies(self):
        ticket=self.ticket(status="resolved",resolved_at=self.now-timedelta(hours=1))
        for author,private,offset in ((self.customer,False,5),(self.admin,True,10),(self.admin,False,30)):
            comment=SupportTicketComment.objects.create(ticket=ticket,author_user=author,is_internal=private,body="Synthetic")
            SupportTicketComment.objects.filter(pk=comment.pk).update(created_at=self.now-timedelta(hours=2)+timedelta(minutes=offset))
        data=vals(support_readings(self.support,self.period))
        self.assertEqual(data["support.response_count",""],1)
        self.assertEqual(data["support.response_seconds",""],Decimal(1800))
        self.assertEqual(data["support.resolution_seconds",""],Decimal(3600))

    def test_support_revocation_and_global_snapshot_denial(self):
        capture(self.admin,self.period)
        day=_current_day(timezone.now())
        with self.assertRaises(PermissionDenied):
            read_snapshot(self.engineer,"support.backlog",day)
        EmployeeProfile.objects.filter(pk=self.engineer_profile.pk).update(status="suspended")
        with self.assertRaises(PermissionDenied):
            support_readings(self.engineer,self.period)

    def job(self,status):
        j=AIJob.objects.create(photographer=self.studio,gallery=self.gallery,task_type="face_detection",status=status)
        AIJob.objects.filter(pk=j.pk).update(queued_at=self.now-timedelta(hours=2),started_at=self.now-timedelta(hours=1),
            completed_at=self.now-timedelta(minutes=30))
        return j

    def test_ai_rates_and_duration(self):
        for status in ("completed","failed","cancelled","queued"):
            self.job(status)
        data=vals(ai_readings(self.finance,self.period))
        self.assertEqual(data["ai.submitted",""],4)
        self.assertEqual(data["ai.success_rate",""],Decimal(50))
        self.assertEqual(data["ai.failure_rate",""],Decimal(50))
        self.assertEqual(data["ai.processing_count",""],1)
        self.assertEqual(data["ai.processing_seconds",""],Decimal(1800))
        self.assertIsNone(data["ai.processing_cost",""])

    def test_ai_empty_denominator(self):
        data=vals(ai_readings(self.finance,self.period))
        self.assertIsNone(data["ai.success_rate",""])
        self.assertEqual(data["ai.processing_count",""],0)

    def test_ledger_settlement_and_reversal_separate(self):
        account,_=AIUsageAccount.objects.get_or_create(photographer=self.studio)
        p,_=AIUsagePeriod.objects.get_or_create(account=account,starts_at=self.period.start,
            defaults={"ends_at":self.period.end,"plan_code_snapshot":"free"})
        def tx(kind,units,parent=None):
            row=AIUsageTransaction.objects.create(account=account,period=p,kind=kind,included_units=units,
                related_transaction=parent,idempotency_key="iw58-"+kind)
            AIUsageTransaction.objects.filter(pk=row.pk).update(created_at=self.period.start)
            return row
        reserve=tx("reserve",10)
        settled=tx("settle",8,reserve)
        tx("release",2,reserve)
        tx("reverse",8,settled)
        tx("purchase_grant",99)
        data=vals(ai_readings(self.admin,self.period))
        self.assertEqual(data["ai.settled_units",""],8)
        self.assertEqual(data["ai.reversed_units",""],8)
        AIUsageTransaction.objects.filter(pk=settled.pk).update(included_units=11)
        self.assertIsNone(vals(ai_readings(self.admin,self.period))["ai.settled_units",""])

    def test_storage_matches_consistent_population(self):
        data=vals(storage_readings(self.engineer))
        self.assertEqual(data["storage.logical_bytes",""],100)
        self.assertEqual(data["storage.galleries",""],1)
        self.assertEqual(data["storage.average_bytes",""],100)
        with self.assertRaises(PermissionDenied):
            storage_readings(self.support)

    def test_system_scope_and_no_health_inference(self):
        for key in ("support.backlog","platform.database"):
            SystemAlert.objects.create(key=key,component="Test",title="Test",message="Test",severity="critical")
        SystemAlert.objects.create(key="platform.closed",component="Test",title="Test",message="Test",status="resolved")
        data=vals(system_readings(self.engineer))
        self.assertEqual(data["system.critical",""],1)
        self.assertIsNone(data["system.dependency_health",""])
        self.assertEqual(vals(system_readings(self.admin))["system.active",""],2)
        with self.assertRaises(PermissionDenied):
            system_readings(self.finance)

    def test_approval_scopes(self):
        ApprovalRequest.objects.create(kind="other",title="Test",reason="Test",requester_user=self.engineer)
        ApprovalRequest.objects.create(kind="other",title="Test",reason="Test",requester_user=self.support)
        self.assertEqual(vals(approval_readings(self.engineer))["approval.pending",""],1)
        self.assertEqual(vals(approval_readings(self.admin))["approval.pending",""],2)

    def test_automation_and_email_permissions(self):
        AutomationJob.objects.create(photographer=self.studio,kind="test",event_key="iw58",target_id=1,status="failed")
        EmailDelivery.objects.create(idempotency_key="iw58",event_key="iw58",subject="Synthetic",plain_body="Test",status="uncertain")
        self.assertEqual(vals(automation_readings(self.admin))["automation.failed",""],1)
        data=vals(email_readings(self.admin,self.period))
        self.assertEqual(data["email.exceptions",""],1)
        self.assertIsNone(data["email.delivery_rate",""])
        for user in (self.engineer,self.finance,self.support):
            with self.assertRaises(PermissionDenied):
                automation_readings(user)
            with self.assertRaises(PermissionDenied):
                email_readings(user,self.period)

    def test_capture_all_contracts_without_probes(self):
        with patch("apps.internal_ops.system_monitoring.run_system_monitoring",side_effect=AssertionError("No probes")):
            run=capture(self.admin,self.period)
        self.assertEqual(set(run.metricsnapshot_set.values_list("definition__key",flat=True)),set(REGISTRY))
        day=_current_day(timezone.now())
        with self.assertRaises(PermissionDenied):
            read_snapshot(self.engineer,"system.active",day)
        with self.assertRaises(PermissionDenied):
            read_snapshot(self.finance,"approval.pending",day)
        self.assertEqual(read_snapshot(self.engineer,"storage.logical_bytes",day)[0]["value"],100)

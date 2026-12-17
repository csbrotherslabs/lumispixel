"""Strategy plans and existing approval evidence; no live effects."""
from datetime import datetime, time, timedelta, timezone as UTC
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from .governance import create_approval, decide_approval
from .intelligence_contracts import Period, Reading, authorize
from .intelligence_snapshots import sync_registry, _publish
from .iw14_strategy import propose, approval_values, read_plan, target_progress, synthetic_variant
from .iw14_models import ProductEvent
from .iw14_contracts import MARKETING_FINANCE_KEYS
from .intelligence_finance import _financial_readings
from .models import ApprovalRequest, Department, EmployeeProfile, GrowthPlan, InternalAuditEvent, InternalRole, MetricAggregationRun, MetricSnapshot

User = get_user_model()


@override_settings(IW14_EVENT_PROCESSING_ENABLED=True)
class StrategyTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email="iw14-strategy@example.test")
        self.reviewer = User.objects.create_superuser(email="iw14-reviewer@example.test")
        self.outsider = User.objects.create_user(email="iw14-outsider@example.test")
        self.department = Department.objects.get(code="executive")
        role = InternalRole.objects.create(code="iw14-strategy-exec", name="Strategy executive", department=self.department)
        self.executive = User.objects.create_user(email="iw14-strategy-exec@example.test",email_verified=True,
            account_status=User.AccountStatus.ACTIVE)
        EmployeeProfile.objects.create(user=self.executive,department=self.department,role=role,
            employee_id="IW14-STRAT",status=EmployeeProfile.Status.ACTIVE)
        self.end = datetime.combine(timezone.now().astimezone(UTC.utc).date(),time.min,tzinfo=UTC.utc)
        self.start = self.end-timedelta(days=1)
        self.window = {"start":self.start.date().isoformat(),"end":self.end.date().isoformat()}

    def target(self, value="10", **extra):
        return propose(self.admin,"target","Activation objective",{
            **self.window,"metric":"growth.observed_events","version":1,"dimension":"",
            "value":value,"direction":"increase",**extra})

    def approve(self,row):
        values=approval_values(self.admin,row.pk)
        with patch("apps.internal_ops.governance._notify"):
            request=create_approval(requester_user=self.admin,requester_employee=None,
                approver_department=self.department,**values)
            decide_approval(approval=request,reviewer_user=self.reviewer,reviewer_employee=None,
                decision=ApprovalRequest.Status.APPROVED,note="Synthetic review")
        return ApprovalRequest.objects.get(pk=request.pk)

    def publish(self,value):
        definitions=sync_registry()
        period=Period(self.start,self.end)
        run=MetricAggregationRun.objects.create(requested_start=period.start,requested_end=period.end,
            status=MetricAggregationRun.Status.SUCCEEDED,finished_at=timezone.now())
        with transaction.atomic():
            _publish(run,definitions,[Reading("growth.observed_events",value)],period,timezone.now())

    def test_target_uses_reviewed_exact_snapshot_and_stale_fails_closed(self):
        row=self.target()
        self.publish(8)
        self.assertIsNone(target_progress(self.admin,row.pk)["actual"])
        self.approve(row)
        self.assertTrue(read_plan(self.executive,row.pk)["reviewed"])
        progress=target_progress(self.admin,row.pk)
        self.assertEqual(progress["actual"],8)
        self.assertEqual(progress["attainment_percent"],Decimal("80"))
        self.assertFalse(progress["met"])
        self.assertEqual(progress["review_signal"],target_progress(self.admin,row.pk)["review_signal"])
        MetricSnapshot.objects.filter(definition__key="growth.observed_events").update(refresh_failed_at=timezone.now())
        self.assertIsNone(target_progress(self.admin,row.pk)["actual"])

    def test_cohort_actual_cannot_bypass_workspace_suppression(self):
        row=self.target(metric="growth.activation_cohort_size")
        self.approve(row)
        definitions=sync_registry()
        period=Period(self.start,self.end)
        for size in (2,10):
            run=MetricAggregationRun.objects.create(requested_start=period.start,requested_end=period.end,
                status=MetricAggregationRun.Status.SUCCEEDED,finished_at=timezone.now())
            with transaction.atomic():
                _publish(run,definitions,[Reading("growth.activation_cohort_size",size),
                    Reading("growth.activated_workspaces",1),Reading("growth.activation_rate",Decimal(100)/size)],
                    period,timezone.now())
            self.assertEqual(target_progress(self.admin,row.pk)["actual"], None if size==2 else 10)

    def test_zero_target_and_revision_binding(self):
        row=self.target("0")
        self.approve(row)
        self.publish(0)
        value=target_progress(self.admin,row.pk)
        self.assertTrue(value["met"])
        self.assertIsNone(value["attainment_percent"])
        revised=propose(self.admin,"target","Revised objective",{**row.payload,"value":"5"},previous=row.pk)
        self.assertEqual(revised.revision,2)
        self.assertIsNone(target_progress(self.admin,row.pk)["actual"])
        self.assertFalse(read_plan(self.admin,revised.pk)["reviewed"])
        with self.assertRaises(ValidationError):
            propose(self.admin,"target","Conflicting revision",row.payload,previous=row.pk)

    def test_approval_digest_tampering_and_no_review_evidence(self):
        row=self.target()
        approval=self.approve(row)
        ApprovalRequest.objects.filter(pk=approval.pk).update(proposed_changes={"policy_version":1,"proposal_digest":"0"*64})
        self.assertFalse(read_plan(self.admin,row.pk)["reviewed"])
        ApprovalRequest.objects.filter(pk=approval.pk).update(proposed_changes=approval_values(self.admin,row.pk)["proposed_changes"])
        InternalAuditEvent.objects.filter(action="approval.request.approved",target_id=approval.reference).delete()
        self.assertFalse(read_plan(self.admin,row.pk)["reviewed"])

    def test_finance_guard_and_no_claim_from_recorded_spend(self):
        payload={**self.window,"channel":"paid_search","currency":"USD","amount":"100.00","source_digest":"a"*64}
        with self.assertRaises(PermissionDenied):
            propose(self.executive,"spend","Marketing spend",payload)
        row=propose(self.admin,"spend","Marketing spend",payload)
        self.approve(row)
        with self.assertRaises(PermissionDenied):
            read_plan(self.executive,row.pk)
        for key in MARKETING_FINANCE_KEYS:
            with self.assertRaises(PermissionDenied):
                authorize(self.executive,key)
        rows={r.key:r for r in _financial_readings(Period(self.start,self.end))}
        self.assertTrue(all(rows[key].value is None for key in MARKETING_FINANCE_KEYS))
        with self.assertRaises(ValidationError):
            propose(self.admin,"spend","Bad spend",{**payload,"amount":"-1"})

    def test_experiment_plan_deterministic_synthetic_only_and_no_tracking(self):
        payload={**self.window,"metric":"growth.activation_rate","version":1,
            "guardrail":"growth.activity_retention_rate","guardrail_version":1,"direction":"increase",
            "sample_per_arm":100,"mde":"0.05","alpha":"0.05","power":"0.8","assignment_unit":"workspace","decision":"not_evaluated","evidence_digest":""}
        row=propose(self.admin,"experiment","Activation experiment",payload)
        unit=uuid4()
        self.assertIn(synthetic_variant(self.admin,row.pk,unit),("A","B"))
        self.assertEqual(synthetic_variant(self.admin,row.pk,unit),synthetic_variant(self.admin,row.pk,unit))
        self.assertFalse(ProductEvent.objects.exists())
        with self.assertRaises(ValidationError):
            propose(self.admin,"experiment","Invalid experiment",{**payload,"traffic_percent":100})
        with override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False):
            with self.assertRaises(PermissionDenied):
                synthetic_variant(self.admin,row.pk,unit)

    def test_campaign_initiative_and_fresh_permissions(self):
        campaign=propose(self.executive,"campaign","Search campaign",{
            **self.window,"channel":"paid_search","objective":"activation"})
        target=self.target()
        initiative=propose(self.executive,"initiative","Activation initiative",{
            **self.window,"target_id":str(target.pk),"category":"activation"})
        self.assertEqual(read_plan(self.admin,initiative.pk)["payload"]["target_id"],str(target.pk))
        with self.assertRaises(PermissionDenied):
            read_plan(self.outsider,campaign.pk)
        User.objects.filter(pk=self.executive.pk).update(email_verified=False)
        with self.assertRaises(PermissionDenied):
            read_plan(self.executive,campaign.pk)
        self.assertEqual(GrowthPlan.objects.count(),3)
        with self.assertRaises(ValidationError):
            propose(self.admin,"campaign","Invalid campaign",{**campaign.payload,"raw_url":"https://example.test"})

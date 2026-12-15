"""Focused cross-domain profile and IW5 history integration."""
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import PhotographerProfile
from apps.galleries.models import Gallery
from apps.billing.models import Subscription, PlanPrice, SubscriptionCommercialTerms
from .models import MetricAggregationRun, MetricSnapshot, InfrastructureCostRecord, Department, InternalRole, EmployeeProfile
from .intelligence_contracts import Period, REGISTRY
from .intelligence_snapshots import capture, sync_registry, _current_day, read_snapshot
from .resource_history import resource_readings
from .infrastructure_accounting import import_cost, allocate_cost


class ResourceHistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_superuser(email="iw10f-admin@example.invalid",password="test-password")
        cls.owner=User.objects.create_user(email="iw10f-owner@example.invalid",password="test-password",primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.studio=PhotographerProfile.objects.create(user=cls.owner,slug="iw10f-studio")
        cls.gallery=Gallery.objects.create(photographer=cls.studio,name="PRIVATE-GALLERY-IW10F",slug="iw10f-gallery",storage_used=1024)
        cls.profile=reverse("internal_ops:photographer_detail",args=[cls.studio.pk])
        cls.storage=reverse("internal_ops:storage_operations")
        cls.ai=reverse("internal_ops:ai_operations")
        cls.cost=reverse("internal_ops:infrastructure_economics")

    def test_profile_uses_owned_workspace_and_read_only_domains(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.profile,{"section":"resources"}).status_code,403)
        self.client.force_login(self.admin)
        before=Subscription.objects.count()
        response=self.client.get(self.profile,{"section":"resources"})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context["resource_profile"]["storage"]["committed_bytes"],1024)
        self.assertIsNone(response.context["resource_profile"]["ai"]["balance"])
        self.assertContains(response,"Historical workspace storage is unavailable")
        self.assertNotContains(response,"PRIVATE-GALLERY-IW10F")
        self.assertEqual(Subscription.objects.count(),before)
        self.assertNotIn("resource_profile",self.client.get(self.profile).context)

    def test_cost_history_and_profile_allocation_separate(self):
        period=(timezone.now().date().replace(day=1)-timedelta(days=1)).strftime("%Y-%m")
        evidence={"provider":"backblaze","service":"storage","currency":"USD","period":period,
            "evidence_reference":"PRIVATE-EVIDENCE-IW10F","attested":True}
        import_cost(self.admin,{**evidence,"provenance":"provider_reported","amount":"12"})
        allocate_cost(self.admin,{**evidence,"policy":"weighted","unit":"byte_days","total_weight":"2","shares":[{"workspace_id":self.studio.pk,"weight":"1"}]})
        self.client.force_login(self.admin)
        response=self.client.get(self.profile,{"section":"resources"})
        self.assertEqual(response.context["resource_profile"]["cost"]["rows"][0]["display"],"USD 6")
        self.assertNotContains(response,"PRIVATE-EVIDENCE-IW10F")
        response=self.client.get(self.cost,{"section":"history","period":period})
        self.assertEqual(len(response.context["cost_history_rows"]),12)
        self.assertEqual(response.context["cost_history_rows"][-1]["reported"],"USD 12")
        self.assertEqual(response.context["cost_history_rows"][-1]["estimated"],"Unavailable")
        self.assertEqual(response.context["cost_history_rows"][0]["reported"],"Unavailable")

    def test_new_readings_and_capture_reuse_existing_registry(self):
        today=_current_day(timezone.now())
        period=Period(today.start-timedelta(days=1),today.start)
        readings={r.key:r.value for r in resource_readings(period)}
        self.assertEqual(readings["resource.committed_bytes"],1024)
        self.assertEqual(readings["resource.attempt_starts"],0)
        run=capture(self.admin,period)
        self.assertIn(run.status,("succeeded","partial"))
        self.assertEqual(read_snapshot(self.admin,"resource.committed_bytes",today)[0]["value"],1024)
        self.assertEqual(read_snapshot(self.admin,"resource.committed_bytes",period)[0]["status"],"unavailable")
        self.assertEqual(read_snapshot(self.admin,"resource.attempt_starts",period)[0]["value"],0)

    def test_missing_and_stale_history_not_zero(self):
        today=_current_day(timezone.now()).start
        day=today-timedelta(days=1)
        definitions=sync_registry()
        run=MetricAggregationRun.objects.create(requested_start=day,requested_end=today,status="succeeded")
        MetricSnapshot.objects.create(definition=definitions["resource.committed_bytes"],run=run,
            period_start=day,period_end=today,calculated_at=today-timedelta(hours=2),status="measured",value=1024)
        self.client.force_login(self.admin)
        response=self.client.get(self.storage,{"section":"history","days":"7"})
        series=response.context["history_series"][2]
        self.assertEqual(series["points"][-1]["status"],"stale")
        self.assertEqual(series["points"][0]["status"],"unavailable")
        self.assertIsNone(series["points"][0]["value"])
        self.assertEqual(series["coverage"],0)
        self.assertEqual(self.client.get(self.ai,{"section":"history","days":"999"}).status_code,404)
        self.assertIsNone(self.client.get(self.ai,{"section":"history"}).context["history_anomaly"])

    def test_history_does_not_collect_or_create_snapshots(self):
        self.client.force_login(self.admin)
        before=MetricSnapshot.objects.count()
        for url in (self.ai,self.storage,self.cost):
            self.assertEqual(self.client.get(url,{"section":"history"}).status_code,200)
        self.assertEqual(MetricSnapshot.objects.count(),before)
        self.assertFalse(InfrastructureCostRecord.objects.exists())

    def test_support_role_cannot_read_resource_domains(self):
        User=get_user_model()
        dept,_=Department.objects.get_or_create(code="customer-support",defaults={"name":"Customer Support"})
        role=InternalRole.objects.create(code="iw10f-support",name="Support",department=dept)
        staff=User.objects.create_user(email="iw10f-support@example.invalid",password="test",
            account_status=User.AccountStatus.ACTIVE,email_verified=True)
        EmployeeProfile.objects.create(user=staff,employee_id="IW10F-SUPPORT",department=dept,role=role,
            status=EmployeeProfile.Status.ACTIVE)
        self.client.force_login(staff)
        response=self.client.get(self.profile,{"section":"resources"})
        self.assertEqual(response.status_code,200)
        self.assertEqual(set(response.context["resource_profile"]),{"observed_at"})
        for url in (self.ai,self.storage,self.cost):
            self.assertEqual(self.client.get(url,{"section":"history"}).status_code,403)

    def test_commercial_terms_are_not_collection_or_historical_plan_evidence(self):
        sub=Subscription.objects.get(photographer=self.studio)
        price=PlanPrice.objects.filter(plan=sub.plan,billing_interval="monthly",currency="USD").first()
        if price is None:
            price=PlanPrice.objects.create(plan=sub.plan,billing_interval="monthly",currency="USD",amount_cents=2000)
        SubscriptionCommercialTerms.objects.create(subscription=sub,plan=sub.plan,catalog_price=price,
            mode="custom",currency="USD",billing_interval="monthly",catalog_amount_cents=2000,
            agreed_amount_cents=1500,starts_on=timezone.now().date(),status="pending_payment",
            approval_reference="iw10f-synthetic-reference")
        self.client.force_login(self.admin)
        response=self.client.get(self.profile,{"section":"resources"})
        rows=response.context["resource_profile"]["commercial"]["rows"]
        self.assertEqual(rows[0]["agreed"],"USD 15")
        self.assertEqual(rows[0]["status"],"pending_payment")
        self.assertContains(response,"Pending payment terms do not establish")
        self.assertNotContains(response,"iw10f-synthetic-reference")

    def test_attempt_volume_rule_requires_eight_complete_measured_days(self):
        today=_current_day(timezone.now()).start
        definitions=sync_registry()
        run=MetricAggregationRun.objects.create(requested_start=today-timedelta(days=8),requested_end=today,status="succeeded")
        for i in range(8,0,-1):
            day=today-timedelta(days=i)
            MetricSnapshot.objects.create(definition=definitions["resource.attempt_starts"],run=run,
                period_start=day,period_end=day+timedelta(days=1),calculated_at=today,status="measured",value=12 if i==1 else 3)
        self.client.force_login(self.admin)
        response=self.client.get(self.ai,{"section":"history"})
        self.assertTrue(response.context["history_anomaly"]["review"])
        MetricSnapshot.objects.filter(definition=definitions["resource.attempt_starts"],period_start=today-timedelta(days=3)).delete()
        self.assertIsNone(self.client.get(self.ai,{"section":"history"}).context["history_anomaly"])

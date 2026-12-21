"""IW14 read-only workspace: authorization, exact grains, coverage and no fact scans."""
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from .intelligence_contracts import Period, Reading, fresh_actor
from .intelligence_snapshots import _current_day, _publish, sync_registry
from .iw14_strategy import propose
from .iw14_workspace import _report, TABS
from .models import Department, EmployeeProfile, InternalRole, MetricAggregationRun, MetricSnapshot, GrowthPlan

User=get_user_model()


class GrowthWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="growth-ui-admin@example.test")
        cls.customer=User.objects.create_user(email="growth-ui-customer@example.test")
        for name,code in (("executive","executive"),("support","customer-support")):
            department=Department.objects.get(code=code)
            role=InternalRole.objects.create(name=name,code="growth-ui-"+name,department=department)
            actor=User.objects.create_user(email=name+"@growth-ui.example.test",email_verified=True,
                account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=actor,department=department,role=role,employee_id="growth-ui-"+name,
                                           status=EmployeeProfile.Status.ACTIVE)
            setattr(cls,name,actor)
        cls.end=_current_day(timezone.now()).start
        cls.start=cls.end-timedelta(days=7)
        cls.period=Period(cls.start,cls.end)
        for i in range(7):
            start=cls.start+timedelta(days=i)
            cls.publish(Period(start,start+timedelta(days=1)),[
                Reading("customer.registrations",2),Reading("growth.observed_gallery_workspaces",2),
                Reading("growth.activation_cohort_size",10),Reading("growth.activated_workspaces",5),
                Reading("growth.activation_rate",Decimal(50)),Reading("finance.platform_revenue",Decimal("20"),"USD")])
        cls.publish(cls.period,[Reading("growth.observed_gallery_workspaces",3)])

    @classmethod
    def publish(cls,period,readings):
        definitions=sync_registry()
        now=timezone.now()
        run=MetricAggregationRun.objects.create(requested_start=period.start,requested_end=period.end,
            status=MetricAggregationRun.Status.SUCCEEDED,finished_at=now)
        with transaction.atomic():
            _publish(run,definitions,readings,period,now)

    def get(self,tab="overview",days="7",**extra):
        return self.client.get(reverse("internal_ops:growth"),{"tab":tab,"days":days,**extra})

    def test_authorized_navigation_and_six_tabs(self):
        self.client.force_login(self.executive)
        for tab in TABS:
            with self.subTest(tab=tab):
                response=self.get(tab)
                self.assertEqual(response.status_code,200)
                self.assertContains(response,"Growth Intelligence")
                self.assertContains(response,'aria-current="page"')
        self.assertNotContains(self.get(),"Platform revenue")
        self.assertNotContains(self.get("marketplace"),"Paid customer acquisition cost")
        self.assertEqual(self.get("fake").status_code,404)
        self.assertEqual(self.client.post(reverse("internal_ops:growth"),{}).status_code,405)
        self.client.force_login(self.support)
        self.assertEqual(self.get().status_code,403)
        self.assertNotContains(self.client.get(reverse("internal_ops:dashboard")),'href="'+reverse("internal_ops:growth")+'"')
        self.client.force_login(self.customer)
        self.assertEqual(self.get().status_code,403)

    def test_exact_distinct_weighted_and_currency(self):
        self.client.force_login(self.admin)
        overview={c["key"]:c for c in self.get().context["metrics"]}
        self.assertEqual(overview["customer.registrations"]["value"],14)
        self.assertEqual(overview["growth.activation_rate"]["value"],50)
        self.assertEqual(overview["finance.platform_revenue"]["value"],140)
        self.assertIsNone(overview["growth.activity_retention_rate"]["value"])
        self.assertIsNone(next(c for c in self.get(currency="EUR").context["metrics"] if c["key"]=="finance.platform_revenue")["value"])
        adoption={c["key"]:c for c in self.get("adoption").context["metrics"]}
        self.assertEqual(adoption["growth.observed_gallery_workspaces"]["value"],3)
        MetricSnapshot.objects.filter(definition__key="growth.observed_gallery_workspaces",
            period_start=self.start,period_end=self.end).delete()
        adoption={c["key"]:c for c in self.get("adoption").context["metrics"]}
        self.assertIsNone(adoption["growth.observed_gallery_workspaces"]["value"])

    def test_missing_stale_small_cohort_and_no_fact_scans(self):
        self.client.force_login(self.admin)
        MetricSnapshot.objects.filter(definition__key="customer.registrations",period_start=self.start).update(refresh_failed_at=timezone.now())
        response=self.get()
        cards={c["key"]:c for c in response.context["metrics"]}
        self.assertEqual(cards["customer.registrations"]["status"],"stale")
        self.assertEqual(response.context["chart"]["coverage"],6)
        MetricSnapshot.objects.filter(definition__key="customer.registrations",period_start=self.start).delete()
        self.assertIsNone(next(c for c in self.get().context["metrics"] if c["key"]=="customer.registrations")["value"])
        self.publish(self.period,[Reading("growth.retention_cohort_size",2),Reading("growth.retained_workspaces",1),Reading("growth.activity_retention_rate",50)])
        card=next(c for c in self.get("retention").context["metrics"] if c["key"]=="growth.activity_retention_rate")
        self.assertEqual(card["status"],"suppressed")
        actor=fresh_actor(self.admin)
        with CaptureQueriesContext(connection) as queries:
            _report(actor,TABS["overview"][3],TABS["overview"][4],self.period,"USD")
        self.assertLessEqual(len(queries),5)
        sql=" ".join(q["sql"].lower() for q in queries)
        for table in ("internal_ops_productevent","internal_ops_productworkspaceday","marketplace_platformbooking"):
            self.assertNotIn(table,sql)

    def test_linked_cohort_counts_fail_closed_across_windows(self):
        self.client.force_login(self.admin)
        small = Period(self.start,self.start+timedelta(days=1))
        self.publish(small,[Reading("growth.activation_cohort_size",2),
            Reading("growth.activated_workspaces",1),Reading("growth.activation_rate",50)])
        self.publish(self.period,[Reading("growth.activation_cohort_size",62),
            Reading("growth.activated_workspaces",31),Reading("growth.activation_rate",50)])
        for days in ("7","30","90"):
            cards={c["key"]:c for c in self.get("acquisition",days=days).context["metrics"]}
            for key in ("growth.activation_cohort_size","growth.activated_workspaces","growth.activation_rate"):
                self.assertIsNone(cards[key]["value"])
                self.assertEqual(cards[key]["status"],"suppressed")
        self.publish(self.period,[Reading("growth.retention_cohort_size",20),
            Reading("growth.retained_workspaces",10),Reading("growth.activity_retention_rate",50)])
        cards={c["key"]:c for c in self.get("retention").context["metrics"]}
        for key in ("growth.retention_cohort_size","growth.retained_workspaces","growth.activity_retention_rate"):
            self.assertIsNone(cards[key]["value"])
            self.assertEqual(cards[key]["status"],"unavailable")

    def test_tab_groups_and_trends_are_authorized_and_bounded(self):
        self.client.force_login(self.admin)
        for tab in TABS:
            response=self.get(tab)
            self.assertEqual(response.status_code,200)
            groups=response.context["metric_groups"]
            keys=[r["key"] for g in groups for r in g["rows"]]
            self.assertEqual(keys,[r["key"] for r in response.context["metrics"]])
            self.assertEqual(len(keys),len(set(keys)))
        response=self.get("acquisition",metric="growth.activation_rate")
        chart=response.context["chart"]
        self.assertEqual(chart["key"],"growth.activation_rate")
        self.assertEqual(chart["coverage"],7)
        self.assertEqual(len(chart["plot"]["points"]),7)
        self.assertContains(response,"Mature activation cohort")
        for key in ("finance.platform_revenue","growth.activation_cohort_size","not-a-metric"):
            self.assertEqual(self.get("acquisition",metric=key).context["chart"]["key"],
                             "customer.registrations")
        self.client.force_login(self.executive)
        response=self.get("overview",metric="finance.platform_revenue")
        self.assertNotContains(response,"Platform revenue")
        self.assertNotIn("finance.platform_revenue",[c["key"] for c in response.context["trend_choices"]])

    def test_chart_distinguishes_zero_missing_stale_and_suppression(self):
        self.client.force_login(self.admin)
        first=Period(self.start,self.start+timedelta(days=1))
        self.publish(first,[Reading("customer.registrations",0)])
        MetricSnapshot.objects.filter(definition__key="customer.registrations",
            period_start=self.start+timedelta(days=1)).delete()
        MetricSnapshot.objects.filter(definition__key="customer.registrations",
            period_start=self.start+timedelta(days=2)).update(refresh_failed_at=timezone.now())
        chart=self.get().context["chart"]
        self.assertEqual(chart["points"][0]["value"],0)
        self.assertTrue(chart["plot"]["zeros"][0])
        self.assertEqual(chart["plot"]["points"][1:3],[None,None])
        self.assertEqual(chart["coverage"],5)
        response=self.get("marketplace")
        self.assertNotIn("plot",response.context["chart"])
        self.assertContains(response,"No measured daily trend")
        self.publish(first,[Reading("growth.activation_cohort_size",2),
            Reading("growth.activated_workspaces",1),Reading("growth.activation_rate",50)])
        response=self.get("acquisition",metric="growth.activation_rate")
        chart=response.context["chart"]
        self.assertEqual(chart["coverage"],0)
        self.assertNotIn("plot",chart)
        self.assertTrue(all(point["value"] is None for point in chart["points"]))

    @override_settings(IW14_EVENT_PROCESSING_ENABLED=True)
    def test_strategy_preview_and_detail_are_read_only_and_scoped(self):
        window={"start":self.start.date().isoformat(),"end":self.end.date().isoformat()}
        campaign=propose(self.executive,"campaign","Synthetic campaign",{**window,"channel":"paid_search","objective":"activation"})
        spend=propose(self.admin,"spend","Restricted spend",{**window,"channel":"paid_search","currency":"USD","amount":"25","source_digest":"a"*64})
        self.client.force_login(self.executive)
        self.assertContains(self.get("strategy"),"Synthetic campaign")
        self.assertNotContains(self.get("strategy"),"Restricted spend")
        detail=reverse("internal_ops:growth_strategy_detail",args=[campaign.pk])
        self.assertContains(self.client.get(detail),"Synthetic campaign")
        self.assertEqual(self.client.get(reverse("internal_ops:growth_strategy_detail",args=[spend.pk])).status_code,404)
        self.assertEqual(self.client.post(detail,{}).status_code,405)
        self.assertEqual(GrowthPlan.objects.count(),2)
        with override_settings(IW14_EVENT_PROCESSING_ENABLED=False):
            self.assertNotContains(self.get("strategy"),"Synthetic campaign")
            self.assertEqual(self.client.get(detail).status_code,404)
        User.objects.filter(pk=self.executive.pk).update(email_verified=False)
        self.assertEqual(self.get().status_code,403)

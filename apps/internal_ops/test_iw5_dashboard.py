"""IW5.10 dashboard acceptance: no source scans, no cross-scope snapshots."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from .models import Department, InternalRole, EmployeeProfile, MetricSnapshot, MetricAggregationRun, SupportTicket
from .intelligence_snapshots import sync_registry, _current_day
from .intelligence_dashboard import dashboard_intelligence


class ExecutiveDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw510-admin@example.com",password="test")
        cls.outsider=User.objects.create_user(email="iw510-guest@example.com",password="test")
        cls.support,cls.support_profile=cls.staff("customer-support")
        cls.engineer,cls.engineer_profile=cls.staff("engineering")
        cls.defs=sync_registry()

    @classmethod
    def staff(cls,code):
        user=User.objects.create_user(email="iw510-"+code+"@example.com",password="test",account_status=User.AccountStatus.ACTIVE)
        dept,_=Department.objects.get_or_create(code=code,defaults={"name":code})
        role=InternalRole.objects.create(name=code,code="iw510-"+code,department=dept)
        profile=EmployeeProfile.objects.create(user=user,employee_id="iw510-"+code,department=dept,role=role,status="active")
        return user,profile

    def setUp(self):
        self.now=timezone.now()
        self.today=_current_day(self.now).start
        self.url=reverse("internal_ops:dashboard")

    def put(self,key,offset,value,dimension="",run=None,stale=False):
        start=self.today-timedelta(days=offset)
        end=start+timedelta(days=1)
        run=run or MetricAggregationRun.objects.create(requested_start=start-timedelta(days=1),requested_end=start,
            status="partial",finished_at=self.now)
        return MetricSnapshot.objects.create(definition=self.defs[key],run=run,dimension=dimension,
            period_start=start,period_end=end,calculated_at=self.now if offset==0 else end-timedelta(minutes=5),
            status="measured" if value is not None else "unavailable",value=value,
            refresh_failed_at=self.now if stale else None)

    def cards(self,response):
        return {c["key"]:c for s in response.context["intelligence"]["sections"] for c in s["cards"]}

    def test_empty_dashboard_no_fake_metrics_or_source_capture(self):
        self.client.force_login(self.admin)
        with patch("apps.internal_ops.intelligence_snapshots._capture",side_effect=AssertionError("No capture")), patch(
            "apps.internal_ops.system_monitoring.run_system_monitoring",side_effect=AssertionError("No probes")):
            response=self.client.get(self.url)
        self.assertContains(response,"No authorized measurements yet")
        self.assertEqual(self.cards(response)["customer.registered"]["values"][0]["status"],"unavailable")
        self.assertFalse(MetricSnapshot.objects.exists())
        self.assertIn("no-store",response["Cache-Control"])

    def test_stock_and_period_flow_are_distinct(self):
        self.put("customer.registered",0,120)
        self.put("customer.registered",7,100)
        for offset in range(1,15):
            self.put("customer.registrations",offset,2 if offset<=7 else 1)
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"days":"7"})
        cards=self.cards(response)
        self.assertEqual(cards["customer.registered"]["values"][0]["value"],120)
        self.assertEqual(cards["customer.registered"]["values"][0]["change"],"+20.0%")
        self.assertEqual(cards["customer.registrations"]["values"][0]["value"],14)
        self.assertEqual(cards["customer.registrations"]["values"][0]["change"],"+100.0%")
        self.assertContains(response,'aria-current="page"')
        self.assertEqual(self.client.get(self.url,{"days":"999"}).context["intelligence"]["days"],30)

    def test_incomplete_flow_stale_stock_and_observed_zero(self):
        self.put("customer.registrations",1,0)
        self.put("customer.registered",0,120,stale=True)
        self.put("system.critical",0,0)
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"days":"7"})
        cards=self.cards(response)
        self.assertIsNone(cards["customer.registrations"]["values"][0]["value"])
        self.assertEqual(cards["customer.registrations"]["values"][0]["coverage"],1)
        self.assertEqual(cards["customer.registered"]["values"][0]["status"],"stale")
        self.assertContains(response,"Observed zero")

    def test_currency_separation(self):
        self.put("finance.outstanding",0,10,"USD")
        self.put("finance.outstanding",0,20,"EUR")
        self.client.force_login(self.admin)
        values=self.cards(self.client.get(self.url))["finance.outstanding"]["values"]
        self.assertEqual({v["display"] for v in values},{"USD 10.00","EUR 20.00"})

    def test_weighted_response_time(self):
        for offset in range(1,8):
            r=self.put("support.response_count",offset,10 if offset==1 else 1)
            self.put("support.response_total_seconds",offset,100 if offset==1 else 20,run=r.run)
        self.client.force_login(self.support)
        value=self.cards(self.client.get(self.url,{"days":"7"}))["support.response_seconds"]["values"][0]
        self.assertEqual(value["value"],Decimal("13.75"))

    def test_no_global_scope_leak_and_department_headcount(self):
        self.put("employee.eligible",0,98765)
        self.put("employee.by_department",0,98765,"department:"+str(self.support_profile.department_id))
        self.put("finance.outstanding",0,98765,"USD")
        self.put("support.backlog",0,98765)
        self.put("system.critical",0,98765)
        self.client.force_login(self.engineer)
        response=self.client.get(self.url)
        self.assertNotContains(response,"98,765")
        cards=self.cards(response)
        for key in ("finance.outstanding","employee.eligible","support.backlog","system.active"):
            self.assertNotIn(key,cards)
        self.assertTrue(all(d["headcount"] is None for d in response.context["department_cards"]))
        self.client.force_login(self.admin)
        response=self.client.get(self.url)
        self.assertContains(response,"98,765")
        self.assertTrue(any(d["headcount"] for d in response.context["department_cards"]))

    def test_invalid_metadata_ignored(self):
        self.put("customer.registered",0,123)
        from .models import MetricDefinition
        MetricDefinition.objects.filter(pk=self.defs["customer.registered"].pk).update(label="drift")
        self.client.force_login(self.admin)
        result=self.cards(self.client.get(self.url))["customer.registered"]["values"][0]
        self.assertIsNone(result["value"])

    def test_revocation_and_nonemployee(self):
        self.client.force_login(self.support)
        self.assertEqual(self.client.get(self.url).status_code,200)
        EmployeeProfile.objects.filter(pk=self.support_profile.pk).update(status="suspended")
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.url).status_code,403)

    def test_read_model_single_snapshot_query(self):
        self.put("customer.registered",0,100)
        with self.assertNumQueries(1):
            dashboard_intelligence(self.admin,None,"7")
        with self.assertNumQueries(1):
            dashboard_intelligence(self.admin,None,"90")

    def test_dashboard_query_budget(self):
        self.client.force_login(self.admin)
        with CaptureQueriesContext(connection) as queries:
            response=self.client.get(self.url,{"days":"90"})
        self.assertEqual(response.status_code,200)
        self.assertLessEqual(len(queries),15)

    def test_urgent_unassigned_drilldown_preserves_scope(self):
        def ticket(subject,**kw):
            return SupportTicket.objects.create(requester=self.outsider,category="other",subject=subject,description="Test",**kw)
        wanted=ticket("IW510 eligible urgent",priority="urgent")
        ticket("IW510 assigned urgent",priority="urgent",assignee=self.support_profile,queue=self.support_profile.department)
        ticket("IW510 resolved urgent",priority="urgent",status="resolved")
        self.client.force_login(self.support)
        response=self.client.get(reverse("internal_ops:tickets"),{"priority":"urgent","unassigned":"1"})
        self.assertEqual([t.pk for t in response.context["tickets"]],[wanted.pk])
        self.assertContains(response,"Unassigned active only")
        self.client.force_login(self.engineer)
        response=self.client.get(reverse("internal_ops:tickets"),{"priority":"urgent","unassigned":"1"})
        self.assertEqual(len(response.context["tickets"]),0)


    def test_refined_hierarchy_preserves_every_authorized_metric_once(self):
        from .intelligence_dashboard import SECTIONS
        iw11_keys = {"system.critical_dependencies_unknown", "system.active_incidents",
            "system.capabilities_at_risk", "system.public_availability", "system.public_coverage",
            "system.mttr_seconds"}
        for user in (self.admin,self.support,self.engineer):
            self.client.force_login(user)
            response=self.client.get(self.url)
            data=response.context["intelligence"]
            headline=[c["key"] for c in data["headline"]]
            secondary=[c["key"] for s in data["sections"] for c in s["secondary"]]
            authorized=set(self.cards(response))
            self.assertLessEqual(len(headline),6)
            self.assertEqual(len(headline+secondary),len(authorized))
            self.assertEqual(set(headline+secondary),authorized)
            for key in {spec[0] for _,specs in SECTIONS for spec in specs}:
                self.assertContains(response,'data-metric="'+key+'"',count=int(key in authorized))
            for section in data["sections"]:
                self.assertTrue(all(c["key"] in authorized for c in section["summary_cards"]))
            if user==self.admin:
                self.assertEqual(len(headline),6)
                self.assertEqual(len(authorized),44)
                self.assertTrue({"automation.workflow_overdue", "automation.exceptions_active", "email.attempt_uncertain"}.issubset(authorized))
                self.assertTrue(iw11_keys.issubset(authorized))
                self.assertTrue({"resource.committed_bytes", "resource.attempt_starts",
                                 "resource.cost_pool_coverage"}.issubset(authorized))
            else:
                self.assertTrue(iw11_keys.isdisjoint(authorized))

    def test_attention_summary_prioritizes_review_stale_and_missing(self):
        self.put("system.critical",0,0)
        self.put("email.exceptions",0,3)
        self.put("ai.failed",0,5,stale=True)
        self.client.force_login(self.admin)
        data=self.client.get(self.url).context["intelligence"]
        self.assertEqual(data["attention_summary"],{"review":1,"stale":1,"unavailable":6})
        sev1 = next(a for a in data["attention"] if a["label"] == "Active SEV1 incidents")
        self.assertEqual(sev1["status"],"unavailable")
        self.assertIsNone(sev1["value"])
        self.assertEqual(sev1["url"],reverse("internal_ops:system_incidents"))
        self.assertEqual(data["attention"][0]["label"],"Email exceptions")
        self.assertEqual(data["attention"][1]["status"],"stale")
        self.assertEqual(data["attention"][-1]["value"],0)
        self.assertEqual(len(data["attention"]),9)

    def test_refined_currency_and_timestamp_details_remain_available(self):
        self.put("finance.outstanding",0,10,"USD")
        self.put("finance.outstanding",0,20,"EUR",stale=True)
        self.client.force_login(self.admin)
        response=self.client.get(self.url)
        card=next(c for c in response.context["intelligence"]["headline"] if c["key"]=="finance.outstanding")
        self.assertEqual({v["dimension"]:v["status"] for v in card["values"]},{"USD":"measured","EUR":"stale"})
        self.assertContains(response,"USD 10.00")
        self.assertContains(response,"EUR 20.00")
        self.assertContains(response,"USD Observed")
        self.assertContains(response,"EUR Observed")
        self.assertEqual(card["url"], reverse("internal_ops:photographer_intelligence"))


    def test_activity_preview_cap_and_scope(self):
        from .dashboard_activity import activity_preview, ACTIVITY_LIMIT
        from .models import InternalAuditEvent
        # Unknown access events must not count toward limited staff scope.
        InternalAuditEvent.objects.bulk_create([
            InternalAuditEvent(category="access",action="internal.dashboard.view",
                target_type="internal_workspace",summary="Synthetic",actor=None)
            for _ in range(ACTIVITY_LIMIT+1)
        ],batch_size=500)
        data=activity_preview(self.admin)
        self.assertEqual(data["activity_today"],ACTIVITY_LIMIT)
        self.assertTrue(data["activity_today_capped"])
        self.assertEqual(len(data["recent_activity"]),8)
        InternalAuditEvent.objects.create(category="access",action="internal.dashboard.view",
            target_type="internal_workspace",summary="Own access",actor=self.engineer_profile)
        restricted=activity_preview(self.engineer)
        self.assertEqual(restricted["activity_today"],1)
        self.assertFalse(restricted["activity_today_capped"])
        self.assertEqual(len(restricted["recent_activity"]),1)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url),"At least 1,000 visible events")

    def test_activity_preview_exact_threshold_and_day_boundaries(self):
        from .dashboard_activity import activity_preview, ACTIVITY_LIMIT
        from .models import InternalAuditEvent
        from datetime import datetime, time
        day=timezone.localdate()
        start=timezone.make_aware(datetime.combine(day,time.min))
        end=timezone.make_aware(datetime.combine(day+timedelta(days=1),time.min))
        rows=InternalAuditEvent.objects.bulk_create([
            InternalAuditEvent(category="access",action="internal.dashboard.view",
                target_type="internal_workspace",summary="Synthetic")
            for _ in range(ACTIVITY_LIMIT+2)
        ],batch_size=500)
        InternalAuditEvent.objects.filter(pk__in=[r.pk for r in rows[:ACTIVITY_LIMIT]]).update(created_at=start)
        InternalAuditEvent.objects.filter(pk=rows[-2].pk).update(created_at=start-timedelta(microseconds=1))
        InternalAuditEvent.objects.filter(pk=rows[-1].pk).update(created_at=end)
        result=activity_preview(self.admin,day=day)
        self.assertEqual(result["activity_today"],ACTIVITY_LIMIT)
        self.assertFalse(result["activity_today_capped"])

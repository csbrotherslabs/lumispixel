"""Reporting workspace acceptance: view/source gates, bounded reads and mutations."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Department, EmployeeProfile, InternalRole
from .reporting.models import ReportRequest, ReportRun, ReportSchedule
from .reporting.permissions import catalog
from .reporting.services import request_report
from .reporting.workspace import TABS, _presentation, _chart_plot, _number_text
from .reporting.preview import preview
from .test_iw15_business import window

User = get_user_model()


class ReportingWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw15f-admin@example.test")
        cls.other = User.objects.create_superuser(email="iw15f-other@example.test")
        cls.customer = User.objects.create_user(email="iw15f-customer@example.test")
        department = Department.objects.get(code="customer-support")
        role = InternalRole.objects.create(name="Reporting support",code="iw15f-support",department=department)
        cls.support = User.objects.create_user(email="iw15f-support@example.test",email_verified=True,
                                               account_status=User.AccountStatus.ACTIVE)
        EmployeeProfile.objects.create(user=cls.support,department=department,role=role,
                                       employee_id="IW15F-SUPPORT",status=EmployeeProfile.Status.ACTIVE)

    def get(self, **params):
        return self.client.get(reverse("internal_ops:reporting"),params)

    def submit(self, **params):
        return self.client.post(reverse("internal_ops:reporting_action"),params)

    def generation(self, key="GR01"):
        today=timezone.now().date()
        return {"action":"generate","report":key,"token":str(uuid4()),"format":"csv","currency":"",
                "start":(today-timedelta(days=1)).isoformat(),"end":(today-timedelta(days=1)).isoformat()}

    @override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False)
    def test_read_only_navigation_all_tabs_no_mutations(self):
        self.client.force_login(self.admin)
        for key, label, _ in TABS:
            with self.subTest(tab=key):
                response=self.get(tab=key)
                self.assertEqual(response.status_code,200)
                self.assertContains(response,"Reporting Center")
                self.assertContains(response,'aria-current="page"')
        content=self.get().content.decode()
        self.assertLess(content.index('aria-label="Growth Intelligence"'),content.index('aria-label="Reporting Center"'))
        self.assertNotContains(self.get(tab="catalog",report="GR01"),"Generate report")
        self.assertEqual(self.submit(**self.generation()).status_code,403)
        self.assertEqual(ReportRequest.objects.count(),0)
        self.assertEqual(self.get(tab="fake").status_code,404)

    def test_catalog_only_authorized_and_preview_not_found(self):
        self.client.force_login(self.support)
        response=self.get(tab="catalog")
        allowed={d.key for d in catalog(self.support)}
        self.assertEqual({d.key for group in response.context["groups"] for d in group["reports"]},allowed)
        self.assertIn("GR01",allowed)
        self.assertEqual(self.get(tab="catalog",report="EX01").status_code,404)
        self.assertEqual(self.submit(**self.generation()).status_code,403)
        self.client.force_login(self.customer)
        self.assertEqual(self.get().status_code,403)

    def test_iw16_preview_source_link_requires_independent_module_access(self):
        self.client.force_login(self.support)
        response = self.get(tab="catalog", report="GR01")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Open source workspace:")
        self.assertEqual(self.client.get(reverse("internal_ops:growth")).status_code, 403)
        self.client.force_login(self.admin)
        response = self.get(tab="catalog", report="GR01")
        self.assertContains(response, 'href="' + reverse("internal_ops:growth") +
                            '">Open source workspace: Growth Intelligence</a>')
        self.assertEqual(self.client.get(reverse("internal_ops:growth")).status_code, 200)

    def test_period_and_currency_validation_and_source_minimization(self):
        self.client.force_login(self.admin)
        for params in ({"start":"bad","end":"2020-01-01"},{"start":"2020-01-01","end":"2020-05-01"},
                       {"currency":"INVALID"}):
            response=self.get(tab="catalog",report="GR01",**params)
            self.assertEqual(response.status_code,400)
            self.assertNotContains(response,"Metric detail",status_code=400)
        view=_presentation(preview(self.admin,"GR01",window(1)),None)
        self.assertTrue(view["metrics"])
        self.assertTrue(all(m["current"]["display"]=="—" for m in view["metrics"]))
        self.assertTrue(all(m["current"]["state"]=="unavailable" for m in view["metrics"]))

    @override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
    def test_admission_idempotency_csrf_and_owner_library(self):
        self.client.force_login(self.admin)
        payload=self.generation()
        self.assertContains(self.get(tab="catalog",report="GR01"),"Generate report")
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin)
        self.assertEqual(csrf.post(reverse("internal_ops:reporting_action"),payload).status_code,403)
        self.assertEqual(self.client.get(reverse("internal_ops:reporting_action")).status_code,405)
        self.assertRedirects(self.submit(**payload),reverse("internal_ops:reporting")+"?tab=library")
        self.assertEqual(self.submit(**payload).status_code,302)
        row=ReportRequest.objects.get()
        self.assertContains(self.get(tab="library"),"Customer Acquisition")
        self.client.force_login(self.other)
        self.assertNotContains(self.get(tab="library"),"Customer Acquisition")
        self.assertEqual(self.submit(action="cancel",id=str(row.pk)).status_code,403)
        self.client.force_login(self.admin)
        self.assertEqual(self.submit(action="cancel",id=str(row.pk)).status_code,302)
        row.refresh_from_db()
        self.assertEqual(row.status,"cancelled")

    @override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
    def test_schedule_controls_and_preview_only_governance(self):
        self.client.force_login(self.admin)
        self.assertNotContains(self.get(tab="catalog",report="TS01"),"Generate report")
        self.assertEqual(self.submit(**self.generation("TS01")).status_code,403)
        payload={"action":"schedule","report":"GR01","cadence":"weekly","format":"csv","token":str(uuid4())}
        self.assertEqual(self.submit(**payload).status_code,302)
        row=ReportSchedule.objects.get()
        self.assertContains(self.get(tab="schedules"),"Weekly")
        self.assertEqual(self.submit(action="pause",id=str(row.pk)).status_code,302)
        row.refresh_from_db()
        self.assertFalse(row.active)
        self.assertEqual(self.submit(action="resume",id=str(row.pk)).status_code,302)
        row.refresh_from_db()
        self.assertTrue(row.active)
        self.client.force_login(self.other)
        self.assertEqual(self.submit(action="pause",id=str(row.pk)).status_code,403)

    @override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
    def test_library_cursor_and_no_work_for_catalog(self):
        self.client.force_login(self.admin)
        with patch("apps.internal_ops.reporting.workspace.preview") as mocked:
            self.assertEqual(self.get(tab="catalog").status_code,200)
            self.assertEqual(self.get(tab="library").status_code,200)
            mocked.assert_not_called()
        for _ in range(21):
            request_report(self.admin,"GR01",window(1),token=uuid4(),format="csv")
        response=self.get(tab="library")
        self.assertEqual(len(response.context["records"]),20)
        next_page=self.client.get(response.context["next_url"])
        self.assertEqual(len(next_page.context["records"]),1)
        self.assertNotIn(next_page.context["records"][0]["pk"],{r["pk"] for r in response.context["records"]})

    @override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
    def test_attempt_history_is_owner_scoped(self):
        self.client.force_login(self.admin)
        row=request_report(self.admin,"GR01",window(1),token=uuid4(),format="csv")
        attempt=ReportRun.objects.create(request=row,attempt=1)
        self.assertContains(self.get(tab="activity"),"Customer Acquisition")
        self.assertEqual(self.get(tab="activity").context["attempts"][0]["attempt"],attempt.attempt)
        self.client.force_login(self.other)
        self.assertNotContains(self.get(tab="activity"),"Customer Acquisition")


class ReportingPresentationTests(SimpleTestCase):
    def test_chart_preserves_signed_values_zero_and_missing(self):
        points=[{"date":f"2026-01-{i+1:02d}", "number":v} for i,v in
                enumerate((Decimal("-3"),None,Decimal(0),Decimal("8.125")))]
        plot=_chart_plot(points)
        self.assertLess(plot["points"][0],plot["zero"])
        self.assertIsNone(plot["points"][1])
        self.assertEqual(plot["points"][2],plot["zero"])
        self.assertEqual(plot["zeros"],[False,False,True,False])
        self.assertGreater(plot["points"][3],plot["zero"])
        self.assertGreaterEqual(min(t["position"] for t in plot["ticks"]),0)
        self.assertLessEqual(max(t["position"] for t in plot["ticks"]),1)
        self.assertLessEqual(len(plot["ticks"]),7)
        self.assertEqual(plot["start"],points[0]["date"])
        self.assertEqual(plot["end"],points[-1]["date"])

    def test_chart_zero_only_and_unavailable(self):
        points=[{"date":"2026-01-01","number":None}]
        self.assertIsNone(_chart_plot(points))
        points[0]["number"]=Decimal(0)
        plot=_chart_plot(points)
        self.assertEqual(plot["points"],[plot["zero"]])
        self.assertEqual(plot["zero"],0)
        self.assertEqual(_number_text("1000000.000000"),"1,000,000")
        self.assertEqual(_number_text("-123456.123456"),"-123,456.123456")
        self.assertEqual(_number_text("0.000000"),"0")
        self.assertEqual(_number_text("Healthy"),"Healthy")

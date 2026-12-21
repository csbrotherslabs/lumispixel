from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .test_iw11_incidents import employee
from .monitoring_contracts import registry
from .system_presentation import history_charts, evidence_groups, decorate_checks, worker_summary
from .models import SystemAlert, HealthObservation, MonitoringRun, DependencyHealthState


class SystemWorkspaceTests(TestCase):
    def setUp(self):
        self.admin=get_user_model().objects.create_superuser(email="iw11-ui@example.invalid",password="test")
        self.client.force_login(self.admin)
        self.root=reverse("internal_ops:system")

    def test_all_sections_are_read_only_and_use_shared_shell(self):
        routes=[self.root,self.root+"?section=infrastructure",self.root+"?section=workers",self.root+"?section=evidence",
            reverse("internal_ops:system_incidents"),reverse("internal_ops:system_reliability"),reverse("internal_ops:system_maintenance")]
        with patch("apps.internal_ops.monitoring_engine._probe") as probe, patch("apps.internal_ops.reliability_history.capture") as capture:
            for url in routes:
                with self.subTest(url=url):
                    response=self.client.get(url)
                    self.assertEqual(response.status_code,200)
                    self.assertContains(response,"System Health")
                    self.assertContains(response,'aria-label="System health sections"')
            probe.assert_not_called()
            capture.assert_not_called()
        self.assertFalse(MonitoringRun.objects.exists())

    def test_scopes_and_hidden_navigation(self):
        support,_=employee("customer-support","iw11-ui-support")
        self.client.force_login(support)
        response=self.client.get(self.root)
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,"Workers &amp; Scheduler")
        self.assertNotContains(response,"Data Evidence")
        self.assertNotContains(response,"Critical monitoring evidence incomplete")
        for section in ("infrastructure","workers","evidence"):
            self.assertEqual(self.client.get(self.root,{"section":section}).status_code,404)
        self.assertEqual(self.client.get(reverse("internal_ops:system_incidents")).status_code,403)
        self.assertEqual(self.client.get(reverse("internal_ops:system_reliability")).status_code,403)

    def test_overview_unverified_evidence_warning_uses_existing_summary(self):
        response=self.client.get(self.root)
        metric=next(m for m in response.context["summary_metrics"] if m["label"] == "Unverified critical signals")
        self.assertGreater(metric["value"],0)
        self.assertContains(response,"Critical monitoring evidence incomplete")
        self.assertContains(response,f'{metric["value"]} unverified critical signal')

    def test_grouped_evidence_covers_registry_without_duplicates(self):
        response=self.client.get(self.root,{"section":"evidence"})
        groups=response.context["evidence_groups"]
        keys=[c["key"] for g in groups for c in g["cards"]]
        self.assertEqual(len(keys),len(set(keys)))
        self.assertEqual(set(keys),{c.key for c in registry()})
        self.assertContains(response,"Open evidence",count=len(keys))

    def test_worker_missing_is_not_zero_and_zero_is_preserved(self):
        self.assertIsNone(worker_summary([])[0]["value"])
        rows=[{"key":"platform.queue_backlog","metric_values":{"default_ready":0}}]
        self.assertEqual(worker_summary(rows)[1]["value"],0)

    def test_chart_gaps_are_not_connected(self):
        now=timezone.now().date()
        points=[{"day":now+timedelta(days=i),"values":{"observed_availability":v}} for i,v in enumerate((100,None,0))]
        chart=history_charts(points,{"observed_availability":"Availability"})[0]
        self.assertEqual(chart["known"],2)
        self.assertEqual(len(chart["segments"]),2)
        self.assertEqual(chart["coords"][-1]["value"],0)
        self.assertEqual(chart["coords"][-1]["y"],126)

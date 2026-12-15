"""Focused AI History dashboard and evidence-preservation tests."""
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .ai_history_presentation import ai_history_dashboard
from .intelligence_snapshots import _current_day, sync_registry
from .models import MetricAggregationRun, MetricSnapshot


class AIHistoryPremiumTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(
            email="ai-history-premium@example.invalid", password="test"))
        self.url = reverse("internal_ops:ai_operations")

    def test_empty_and_windows(self):
        before = MetricSnapshot.objects.count()
        for window in ("7", "30", "90"):
            response = self.client.get(self.url, {"section": "history", "days": window})
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Historical performance")
            self.assertContains(response, "No historical processing data", count=1)
            self.assertContains(response, "No historical credit data", count=1)
            self.assertContains(response, "Daily historical records")
            self.assertContains(response, "Complete UTC days only")
            dashboard = response.context["history_dashboard"]
            self.assertEqual(len(dashboard["rows"]), int(window))
            self.assertTrue(all(m["total"] == "—" for m in dashboard["summary"]))
        self.assertEqual(MetricSnapshot.objects.count(), before)

    def test_measured_zero_and_missing_are_distinct(self):
        today = _current_day(timezone.now()).start
        day = today - timedelta(days=1)
        definition = sync_registry()["resource.attempt_starts"]
        run = MetricAggregationRun.objects.create(requested_start=day, requested_end=today, status="succeeded")
        MetricSnapshot.objects.create(definition=definition, run=run, period_start=day,
            period_end=today, calculated_at=today, status="measured", value=0)
        response = self.client.get(self.url, {"section": "history", "days": "7"})
        dashboard = response.context["history_dashboard"]
        self.assertEqual(dashboard["summary"][0]["total"], "0")
        self.assertEqual(dashboard["summary"][0]["missing"], 6)
        self.assertEqual(dashboard["charts"][0]["traces"][0]["dots"], "M600.00,144.00h0.01")
        self.assertContains(response, "1/7 measured days")
        self.assertNotContains(response, "No historical processing data")
        self.assertIsNone(response.context["history_anomaly"])

    def test_shared_scale_and_gaps_exclude_stale_values(self):
        today = _current_day(timezone.now()).start.date()
        def points(values):
            return [{"day": today - timedelta(days=3-i), "value": Decimal(value) if value is not None else None,
                     "status": status, "display": str(value), "observed": None}
                    for i, (value, status) in enumerate(values)]
        unavailable = [(None, "unavailable")] * 3
        dashboard = ai_history_dashboard([
            {"points": points(values)} for values in (
                [(8, "measured"), (100, "stale"), (0, "measured")],
                [(4, "measured"), (None, "unavailable"), (2, "measured")],
                unavailable, [(200, "measured"), (0, "measured"), (5, "measured")], unavailable)
        ])
        processing, credits = dashboard["charts"]
        self.assertEqual(processing["ticks"][0], "8")
        self.assertEqual(credits["ticks"][0], "200")
        self.assertEqual(dashboard["summary"][0]["total"], "8")
        self.assertEqual(dashboard["summary"][0]["stale"], 1)
        self.assertEqual(processing["traces"][0]["line"], "M0.00,0.00 M600.00,144.00")
        self.assertEqual(dashboard["rows"][1]["cells"][0]["status"], "stale")

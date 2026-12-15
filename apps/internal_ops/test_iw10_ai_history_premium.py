"""Focused AI History UI acceptance; historical source contracts stay in Batch F."""
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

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
            self.assertContains(response, "Performance &amp; usage history")
            self.assertContains(response, "No measured days in this window")
            self.assertContains(response, "Daily records", count=5)
            self.assertContains(response, "Complete UTC days only")
            self.assertEqual(len(response.context["history_series"][0]["points"]), int(window))
        self.assertEqual(MetricSnapshot.objects.count(), before)

    def test_measured_zero_and_missing_are_distinct(self):
        today = _current_day(timezone.now()).start
        day = today - timedelta(days=1)
        definition = sync_registry()["resource.attempt_starts"]
        run = MetricAggregationRun.objects.create(requested_start=day, requested_end=today, status="succeeded")
        MetricSnapshot.objects.create(definition=definition, run=run, period_start=day,
            period_end=today, calculated_at=today, status="measured", value=0)
        response = self.client.get(self.url, {"section": "history", "days": "7"})
        self.assertContains(response, 'class="ah-mark ah-zero"', count=1)
        self.assertContains(response, 'class="ah-mark ah-missing"', count=6)
        self.assertNotContains(response, "No measured days in this window")
        self.assertContains(response, "1/7 days measured")
        self.assertIsNone(response.context["history_anomaly"])

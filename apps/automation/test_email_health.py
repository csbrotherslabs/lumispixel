from datetime import timedelta
from unittest.mock import patch
from django.test import SimpleTestCase
from django.utils import timezone
from .email_health import reconciliation_health

class EmailHealthTests(SimpleTestCase):
    def test_missing_heartbeat_is_unknown(self):
        with patch("apps.automation.email_health.cache.get_many", return_value={}):
            result = reconciliation_health({"uncertain": 2})
        self.assertEqual(result["state"], "Unknown")
        self.assertIn("Uncertain deliveries: 2", result["alerts"])

    def test_heartbeat_states(self):
        now = timezone.now()
        for age, outcome, expected in [(1, "completed", "Healthy"), (1, "degraded", "Degraded"), (6, "completed", "Stale")]:
            with self.subTest(expected=expected):
                values = {"email:reconcile:last_finished": (now-timedelta(minutes=age)).isoformat(),
                          "email:reconcile:last_result": outcome}
                with patch("apps.automation.email_health.cache.get_many", return_value=values):
                    self.assertEqual(reconciliation_health({}, now)["state"], expected)

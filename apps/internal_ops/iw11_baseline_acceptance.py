"""Synthetic authenticated System GET benchmark; compatible with IW10 base and IW11."""
import json
import math
from statistics import median
from time import perf_counter

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .iw3_fixtures import assert_test_database
from .models import SystemAlert


class SystemBaselineAcceptance(TestCase):
    def test_system_get_baseline(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        admin = get_user_model().objects.create_superuser(
            email="iw11-baseline@example.invalid", password="test-pass-123")
        self.client.force_login(admin)
        url = reverse("internal_ops:system")
        for size in (0, 1000):
            if size:
                SystemAlert.objects.bulk_create([
                    SystemAlert(key=f"platform.synthetic.{i}", component="Synthetic",
                                title="Synthetic test alert", message="Synthetic")
                    for i in range(size)], batch_size=250)
            for _ in range(3):
                self.assertEqual(self.client.get(url).status_code, 200)
            elapsed, counts = [], []
            for _ in range(20):
                start = perf_counter()
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(url)
                elapsed.append((perf_counter() - start) * 1000)
                counts.append(len(queries))
                self.assertEqual(response.status_code, 200)
            print("IW11_BASELINE " + json.dumps({
                "alerts": size, "samples": len(elapsed), "p50_ms": round(median(elapsed), 2),
                "p95_ms": round(sorted(elapsed)[math.ceil(len(elapsed) * .95) - 1], 2),
                "min_queries": min(counts), "max_queries": max(counts),
                "database": connection.vendor,
            }), flush=True)

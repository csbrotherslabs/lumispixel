from pathlib import Path
from tempfile import TemporaryDirectory
import json

from django.test import SimpleTestCase

from scripts.iw3_profile_report import ROUTES, compare, read_report, p95


class IW3ProfileReportTests(SimpleTestCase):
    def test_p95_requires_thirty_samples(self):
        self.assertIsNone(p95([1]*29))
        self.assertEqual(p95(list(range(1, 31))), 29)

    def test_equal_cohort_comparison_and_invalid_sample_rejection(self):
        with TemporaryDirectory() as temp:
            before, after = [Path(temp)/name for name in ("before.jsonl", "after.jsonl")]
            def emit(path, elapsed, status=200):
                rows = [{"event": "internal_request_timing", "route": "internal_ops:"+route,
                    "status": status, "html_bytes": 1000, "app_ms": elapsed, "db_queries": 5,
                    "db_ms": 10, "database": {"connect_ms": 0},
                    "target_mode": "local", "gallery_storage": "local",
                    "connection_policy": {"engine": "postgresql", "transaction_pooling": True,
                    "max_age": 0, "health_checks": True}, "private_value": "never-report"}
                    for route in ROUTES for _ in range(31)]
                path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            emit(before, 900)
            emit(after, 350)
            result = compare(read_report(before), read_report(after))
            self.assertTrue(result["targets_met"])
            self.assertNotIn("never-report", json.dumps(result))
            emit(after, 350, status=403)
            with self.assertRaises(ValueError):
                read_report(after)

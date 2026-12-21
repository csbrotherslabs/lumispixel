"""Tests for safe browser-report correlation and diagnostic labels."""
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase

from scripts.ip5_acceptance import allowed_url, backend_match, events_since, summarize


def example_event():
    return {
        "event": "internal_request_timing",
        "route": "photographer_workspace:gallery_workspace",
        "variant": "scoped", "tab": "photos", "status": 200,
        "html_bytes": 2000, "app_ms": 800, "db_queries": 15, "db_ms": 500,
        "database": {"connect_count": 0, "connect_ms": 0, "health_ms": 50},
        "connection_policy": {"max_age": 60, "transaction_pooling": True},
        "target_mode": "remote", "gallery_storage": "b2",
        "unexpected_private_field": "never-export",
    }


class AcceptanceReportTests(SimpleTestCase):
    def test_loopback_only(self):
        self.assertTrue(allowed_url("http://127.0.0.1:8765/"))
        for url in ("https://lumispixel.com/", "http://localhost:8765/",
                    "http://127.0.0.1:8000/", "http://user@127.0.0.1:8765/"):
            self.assertFalse(allowed_url(url))

    def test_correlation_requires_exact_one_successful_matching_document(self):
        event = example_event()
        route = (event["route"],)
        self.assertIsNone(backend_match([event], route, "overview"))
        self.assertIsNone(backend_match([event, event], route, "photos"))
        self.assertIsNone(backend_match([{**event, "status": 302}], route, "photos"))
        result = backend_match([event], route, "photos")
        self.assertEqual(result["db_queries"], 15)
        self.assertNotIn("unexpected_private_field", result)

    def test_read_only_complete_timing_events_after_offset(self):
        import json
        with TemporaryDirectory() as temp:
            path = Path(temp) / "log"
            path.write_bytes(b"private initial log\n")
            offset = path.stat().st_size
            with path.open("ab") as stream:
                stream.write((json.dumps(example_event(), separators=(",", ":"))+"\n").encode())
                stream.write(b"raw request log\n")
            self.assertEqual(len(list(events_since(path, offset))), 1)

    def test_p95_not_reported_for_small_sample(self):
        event = example_event()
        back = backend_match([event], (event["route"],), "photos")
        samples = [{"ok": True, "sample": i, "backend": back, "browser": {"foreground": True}}
                   for i in range(1, 7)]
        summary = summarize("gallery_photos", samples)
        self.assertEqual(summary["warm_samples"], 5)
        self.assertIsNone(summary["p95_app_ms"])
        self.assertTrue(summary["median_target_met"])
        self.assertEqual(summary["median_app_ms"], 800)
        self.assertIsNone(summary["median_lcp_ms"])

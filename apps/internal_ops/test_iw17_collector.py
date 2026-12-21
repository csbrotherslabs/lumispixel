"""Independent end-to-end collector-cycle validation, without Django or network."""
import hashlib
import hmac
from http.client import HTTPException
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from scripts import iw11_independent_monitor as collector

ORIGIN = "https://app.example.invalid"
RELAY = "https://alerts.example.invalid"
HEARTBEAT = "https://heartbeat.example.invalid"
SECRET = "synthetic-qualification-signing-key"


class CollectorCycleTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "spool.sqlite3"
        env = patch.dict(collector.os.environ, {"IW11_CDN_PROBE_URL": "", "IW11_CDN_PROBE_SHA256": ""})
        env.start()
        self.addCleanup(env.stop)
        self.health = 503
        self.ingress = 503
        self.relay = 200
        self.heartbeat = 200
        self.sent = []
        self.alerts = []
        self.beats = 0

    def http(self, url, *, body=None, headers=None, limit=256):
        if url.startswith(ORIGIN + "/health/"):
            return self.health, b'{"status":"ok"}' if self.health == 200 else b""
        if url == ORIGIN + "/api/monitoring/v1/evidence/":
            self.sent.append((body, headers))
            return self.ingress, b'{"status":"accepted"}'
        if url == RELAY:
            self.alerts.append(json.loads(body))
            return self.relay, b""
        if url == HEARTBEAT:
            self.beats += 1
            self.assertEqual(json.loads(body), {"status": "sampled"})
            return self.heartbeat, b""
        self.fail("Unexpected network destination")

    def cycle(self, stamp):
        db = collector.open_spool(self.path)
        try:
            with patch.object(collector, "http", side_effect=self.http), patch.object(collector.time, "time", return_value=stamp):
                return collector.run_cycle(db, environment="dev", source="availability",
                    origin=ORIGIN, secret=SECRET, webhook=RELAY, heartbeat=HEARTBEAT)
        finally:
            db.close()

    def test_reopened_spool_preserves_exact_evidence_and_resigns(self):
        first = self.cycle(1000)
        self.assertEqual(first["pending_count"], 1)
        self.assertFalse(first["spool_drained"])
        self.assertFalse(first["evidence_delivery_ok"])
        self.assertTrue(first["alert_delivery_ok"])
        self.assertTrue(first["heartbeat_ok"])
        self.health = self.ingress = 200
        second = self.cycle(1060)
        self.assertTrue(second["spool_drained"])
        self.assertIsNone(second["oldest_pending_age_seconds"])
        self.assertEqual(self.sent[0][0], self.sent[1][0])
        self.assertEqual(json.loads(self.sent[1][0])["observed_at"], 1000)
        self.assertNotEqual(self.sent[0][1]["X-IW11-Signature"], self.sent[1][1]["X-IW11-Signature"])
        for body, headers in self.sent:
            stamp = headers["X-IW11-Timestamp"]
            expected = hmac.new(SECRET.encode(), b"availability\n" + stamp.encode() + b"\n" + body, hashlib.sha256).hexdigest()
            self.assertEqual(headers["X-IW11-Signature"], expected)
        self.assertEqual([a["status"] for a in self.alerts], ["unhealthy"]*2 + ["healthy"]*2)
        self.assertEqual(self.beats, 2)

    def test_alert_and_heartbeat_failures_are_independent_of_ingress(self):
        self.ingress = 200
        self.relay = self.heartbeat = 503
        first = self.cycle(1000)
        self.assertTrue(first["spool_drained"])
        self.assertTrue(first["evidence_delivery_ok"])
        self.assertFalse(first["alert_delivery_ok"])
        self.assertFalse(first["heartbeat_ok"])
        self.relay = self.heartbeat = 200
        second = self.cycle(1060)
        self.assertTrue(second["alert_delivery_ok"])
        self.assertTrue(second["heartbeat_ok"])
        self.assertEqual(len(self.alerts), 4)
        self.cycle(1120)
        self.assertEqual(len(self.alerts), 4)
        self.assertEqual(self.beats, 3)

    def test_successful_delivery_batch_is_not_a_drained_spool(self):
        for stamp in range(1000, 1010):
            self.cycle(stamp)
        self.ingress = 200
        result = self.cycle(1060)
        self.assertTrue(result["evidence_delivery_ok"])
        self.assertFalse(result["spool_drained"])
        self.assertEqual(result["pending_count"], 3)
        self.assertEqual(result["oldest_pending_age_seconds"], 52)
        self.assertTrue(self.cycle(1120)["spool_drained"])

    def test_permanent_rejection_and_transient_backpressure_differ(self):
        self.ingress = 429
        self.assertEqual(self.cycle(1000)["pending_count"], 1)
        self.ingress = 403
        self.assertEqual(self.cycle(1060)["pending_count"], 2)
        self.ingress = 400
        result = self.cycle(1120)
        self.assertTrue(result["spool_drained"])
        self.assertFalse(result["evidence_delivery_ok"])
        self.assertEqual(result["permanently_rejected_total"], 3)
        self.assertTrue(result["heartbeat_ok"])

    def test_spool_overflow_and_expiry_are_counted(self):
        with patch.object(collector, "MAX_PENDING", 2), patch.object(collector, "MAX_AGE", 100):
            self.cycle(1000)
            self.cycle(1010)
            overflow = self.cycle(1020)
            self.assertEqual(overflow["dropped"], 1)
            self.assertEqual(overflow["pending_count"], 2)
            expired = self.cycle(1200)
            self.assertEqual(expired["dropped"], 2)
            self.assertEqual(expired["pending_count"], 1)

    def test_cdn_wrong_content_is_not_healthy(self):
        digest = hashlib.sha256(b"synthetic object").hexdigest()
        with patch.object(collector, "http", return_value=(200, b"other object")):
            self.assertEqual(collector.probe_http("platform.cdn_delivery", ORIGIN, digest)["status"], "unavailable")
        with patch.object(collector, "http", return_value=(200, b"synthetic object")):
            self.assertEqual(collector.probe_http("platform.cdn_delivery", ORIGIN, digest)["status"], "healthy")

    def test_probe_transport_exceptions_are_reported_as_unhealthy(self):
        for exc in (OSError("synthetic socket failure"), URLError("synthetic DNS failure"),
                    HTTPException("synthetic HTTP protocol failure")):
            with self.subTest(error=type(exc).__name__), patch.object(collector, "http", side_effect=exc):
                result = collector.probe_http("platform.public_live", ORIGIN)
                self.assertEqual(result["status"], "unhealthy")
                self.assertEqual(result["reason"], "probe_failed")

    def test_ingress_transport_exception_retains_spool_and_heartbeat(self):
        original = self.http

        def broken_ingress(url, **kwargs):
            if url == ORIGIN + "/api/monitoring/v1/evidence/":
                original(url, **kwargs)
                raise OSError("synthetic lost acknowledgement")
            return original(url, **kwargs)

        with patch.object(self, "http", side_effect=broken_ingress):
            result = self.cycle(1000)
        self.assertFalse(result["evidence_delivery_ok"])
        self.assertEqual(result["pending_count"], 1)
        self.assertTrue(result["alert_delivery_ok"])
        self.assertTrue(result["heartbeat_ok"])
        self.ingress = 200
        self.assertTrue(self.cycle(1060)["spool_drained"])
        self.assertEqual(self.sent[0][0], self.sent[1][0])

    def test_relay_transport_exception_delays_notification_not_evidence(self):
        original = self.http

        def broken_relay(url, **kwargs):
            if url == RELAY:
                raise HTTPException("synthetic relay protocol failure")
            return original(url, **kwargs)

        self.ingress = 200
        with patch.object(self, "http", side_effect=broken_relay):
            result = self.cycle(1000)
        self.assertFalse(result["alert_delivery_ok"])
        self.assertTrue(result["evidence_delivery_ok"])
        self.assertTrue(result["spool_drained"])
        self.assertTrue(result["heartbeat_ok"])
        self.assertTrue(self.cycle(1060)["alert_delivery_ok"])
        self.assertEqual(len(self.alerts), 2)

    def test_heartbeat_transport_exception_does_not_undo_delivery(self):
        original = self.http

        def broken_heartbeat(url, **kwargs):
            if url == HEARTBEAT:
                raise URLError("synthetic heartbeat network failure")
            return original(url, **kwargs)

        self.ingress = 200
        with patch.object(self, "http", side_effect=broken_heartbeat):
            result = self.cycle(1000)
        self.assertTrue(result["alert_delivery_ok"])
        self.assertTrue(result["evidence_delivery_ok"])
        self.assertTrue(result["spool_drained"])
        self.assertFalse(result["heartbeat_ok"])
        self.assertTrue(self.cycle(1060)["heartbeat_ok"])

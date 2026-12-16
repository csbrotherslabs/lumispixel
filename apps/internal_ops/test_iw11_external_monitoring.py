import hashlib
import hmac
import json
import sqlite3
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from scripts import iw11_independent_monitor as collector
from .models import MonitoringRun, HealthObservation, DependencyHealthState
from .monitoring_contracts import registry, display_status


SECRET = "availability-test-signing-secret-32"
HOST_SECRET = "host-test-signing-secret-32-bytes"


@override_settings(GALLERY_STORAGE_ENVIRONMENT="dev", IW11_EXTERNAL_AVAILABILITY_SECRET=SECRET,
    IW11_EXTERNAL_HOST_SECRET=HOST_SECRET, IW11_EXTERNAL_PROVIDER_SECRET="", IW11_EXTERNAL_CDN_ENABLED=False)
class ExternalEvidenceTests(TestCase):
    def envelope(self, source="availability", key="platform.public_live", status="healthy", metrics=None, stamp=None):
        return {"version": 1, "environment": "dev", "source": source, "event_id": str(uuid4()),
            "observed_at": int((stamp or timezone.now()).timestamp()), "readings": [{
                "key": key, "status": status, "latency_ms": 10 if status == "healthy" else None,
                "metrics": metrics or {}, "reason": ""}]}

    def post(self, data, *, secret=SECRET, source="availability", sent=None, secure=True):
        body = json.dumps(data, sort_keys=True).encode()
        sent = str(int(timezone.now().timestamp())) if sent is None else str(sent)
        signature = hmac.new(secret.encode(), source.encode()+b"\n"+sent.encode()+b"\n"+body, hashlib.sha256).hexdigest()
        return self.client.post(reverse("iw11_external_evidence"), body, content_type="application/json",
            secure=secure, HTTP_X_IW11_SOURCE=source, HTTP_X_IW11_TIMESTAMP=sent, HTTP_X_IW11_SIGNATURE=signature)

    def test_signed_replay_is_idempotent_and_changed_replay_conflicts(self):
        event = self.envelope()
        self.assertEqual(self.post(event).json(), {"status": "accepted"})
        self.assertEqual(self.post(event).json(), {"status": "duplicate"})
        event["readings"][0]["latency_ms"] = 20
        self.assertEqual(self.post(event).status_code, 409)
        self.assertEqual(HealthObservation.objects.count(), 1)
        self.assertEqual(MonitoringRun.objects.get().kind, "external")

    def test_invalid_scope_signature_age_and_metrics_rejected(self):
        event = self.envelope()
        self.assertEqual(self.post(event, secret="wrong").status_code, 403)
        self.assertEqual(self.post(event, sent=int(timezone.now().timestamp())-301).status_code, 403)
        self.assertEqual(self.post(event, secure=False).status_code, 403)
        event["environment"] = "prod"
        self.assertEqual(self.post(event).status_code, 400)
        event = self.envelope(stamp=timezone.now()-timedelta(days=2))
        self.assertEqual(self.post(event).status_code, 400)
        event = self.envelope(key="platform.database")
        self.assertEqual(self.post(event).status_code, 400)
        event = self.envelope(source="host", key="platform.host_memory", status="observed", metrics={"total_bytes": 10, "available_bytes": 11})
        self.assertEqual(self.post(event, source="host", secret=HOST_SECRET).status_code, 400)
        self.assertEqual(HealthObservation.objects.count(), 0)

    def test_outage_backfill_never_overwrites_newer_recovery(self):
        now = timezone.now()
        self.assertEqual(self.post(self.envelope(stamp=now)).status_code, 200)
        self.assertEqual(self.post(self.envelope(status="unhealthy", stamp=now-timedelta(minutes=10))).status_code, 200)
        latest = DependencyHealthState.objects.get(pk="platform.public_live").observation
        self.assertEqual(latest.status, "healthy")
        contract = next(c for c in registry() if c.key == "platform.public_live")
        self.assertEqual(display_status(contract, latest, now+timedelta(minutes=4)), "stale")
        self.assertEqual(HealthObservation.objects.count(), 2)

    def test_host_source_cannot_write_availability_and_capacity_is_observed(self):
        event = self.envelope(source="host")
        self.assertEqual(self.post(event, source="host", secret=HOST_SECRET).status_code, 400)
        event = self.envelope(source="host", key="platform.host_memory", status="observed",
                              metrics={"total_bytes": 100, "available_bytes": 0})
        self.assertEqual(self.post(event, source="host", secret=HOST_SECRET).status_code, 200)
        row = HealthObservation.objects.get()
        self.assertEqual(row.metrics["available_bytes"], 0)
        self.assertIsNone(row.latency_ms)

    @override_settings(IW11_EXTERNAL_AVAILABILITY_SECRET="")
    def test_disabled_ingestion(self):
        self.assertEqual(self.post(self.envelope()).status_code, 404)


class CollectorTests(SimpleTestCase):
    def test_https_probe_rejects_unexpected_response(self):
        with patch.object(collector, "http", return_value=(200, b'{"status":"ok"}')):
            self.assertEqual(collector.probe_http("platform.public_live", "https://example.invalid")["status"], "healthy")
        with patch.object(collector, "http", return_value=(302, b"")):
            self.assertEqual(collector.probe_http("platform.public_live", "https://example.invalid")["status"], "unavailable")
        with patch.object(collector, "http", return_value=(503, b"")):
            self.assertEqual(collector.probe_http("platform.public_live", "https://example.invalid")["status"], "unhealthy")

    def test_spool_retries_and_independent_alerts_during_ingestion_outage(self):
        db = collector.open_spool(":memory:")
        try:
            readings = [collector.row("platform.public_live", "unhealthy", reason="probe_failed")]
            collector.enqueue(db, "dev", "availability", readings)
            with patch.object(collector, "http", return_value=(503, b"")):
                self.assertFalse(collector.deliver(db, "https://example.invalid", "availability", SECRET))
            self.assertEqual(db.execute("SELECT count(*) FROM pending").fetchone()[0], 1)
            with patch.object(collector, "http", return_value=(200, b'{}')) as send:
                self.assertTrue(collector.notify(db, "https://alerts.example.invalid", "dev", readings))
                self.assertTrue(collector.notify(db, "https://alerts.example.invalid", "dev", readings))
                self.assertEqual(send.call_count, 1)
            with patch.object(collector, "http", return_value=(200, b'{"status":"duplicate"}')):
                self.assertTrue(collector.deliver(db, "https://example.invalid", "availability", SECRET))
            self.assertEqual(db.execute("SELECT count(*) FROM pending").fetchone()[0], 0)
        finally:
            db.close()


    def test_host_capacity_from_bounded_local_counters(self):
        from collections import namedtuple
        with patch.object(collector, "cpu_counters", side_effect=[(100, 40), (200, 60)]), \
             patch.object(collector, "net_counters", side_effect=[(100, 200), (300, 600)]), \
             patch.object(collector, "memory_metrics", return_value={"total_bytes":100, "available_bytes":30}), \
             patch.object(collector.shutil, "disk_usage", return_value=namedtuple("Usage", "total used free")(200, 50, 150)), \
             patch.object(collector.time, "sleep"), patch.object(collector.time, "monotonic", side_effect=[10, 11]), \
             patch.object(collector.subprocess, "run") as process:
            process.return_value.returncode = 0
            process.return_value.stdout = b"active"
            rows = {r["key"]:r for r in collector.host_readings()}
        self.assertEqual(rows["platform.host_cpu"]["metrics"], {"busy_basis_points":8000})
        self.assertEqual(rows["platform.host_network"]["metrics"], {"rx_bytes_per_second":200, "tx_bytes_per_second":400})
        self.assertEqual(rows["platform.host_memory"]["status"], "observed")
        self.assertEqual(rows["platform.beat_process"]["status"], "healthy")

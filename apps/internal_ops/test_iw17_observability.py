"""Qualification of independent evidence against actual Django ingestion and policy."""
import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from scripts import iw11_independent_monitor as collector
from . import incident_engine as incidents, monitoring_engine as engine
from .models import DependencyHealthState, HealthObservation, MonitoringLease, MonitoringRun, SystemIncident
from .monitoring_contracts import display_status, registry
from .test_iw17_collector import ORIGIN, RELAY, HEARTBEAT, SECRET

PROVIDER = "synthetic-provider-qualification-key"
ROTATED = "synthetic-rotated-qualification-key"


@override_settings(GALLERY_STORAGE_ENVIRONMENT="dev", IW11_EXTERNAL_AVAILABILITY_SECRET=SECRET,
    IW11_EXTERNAL_PROVIDER_SECRET=PROVIDER, IW11_EXTERNAL_CDN_ENABLED=False,
    IW11_MONITORING_ENABLED=False)
class IndependentObservabilityTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email="iw17-monitor-admin@example.invalid", password="test-pass-123")
        self.now = timezone.now().replace(microsecond=0)

    def post_raw(self, body, headers):
        return self.client.post(reverse("iw11_external_evidence"), body,
            content_type="application/json", secure=True,
            HTTP_X_IW11_SOURCE=headers["X-IW11-Source"],
            HTTP_X_IW11_TIMESTAMP=headers["X-IW11-Timestamp"],
            HTTP_X_IW11_SIGNATURE=headers["X-IW11-Signature"])

    def envelope(self, source, readings, offset):
        return json.dumps({"version": 1, "environment": "dev", "source": source,
            "event_id": str(uuid4()), "observed_at": int((self.now + timedelta(seconds=offset)).timestamp()),
            "readings": readings}, sort_keys=True).encode()

    def post(self, body, source, secret):
        sent = str(int(timezone.now().timestamp()))
        sig = hmac.new(secret.encode(), source.encode()+b"\n"+sent.encode()+b"\n"+body, hashlib.sha256).hexdigest()
        return self.post_raw(body, {"X-IW11-Source": source, "X-IW11-Timestamp": sent, "X-IW11-Signature": sig})

    def test_lost_ack_replay_and_incident_recovery_without_internal_worker(self):
        run = engine.request_run("command", key="iw17-no-worker")
        token = engine.claim(run.pk)
        self.assertIsNotNone(token)
        db = collector.open_spool(":memory:")
        self.addCleanup(db.close)
        alerts, beats, outcomes = [], [], []
        health = 503

        def http(url, *, body=None, headers=None, limit=256):
            if url.startswith(ORIGIN + "/health/"):
                return health, b'{"status":"ok"}' if health == 200 else b""
            if url == ORIGIN + "/api/monitoring/v1/evidence/":
                response = self.post_raw(body, headers)
                self.assertEqual(response.status_code, 200)
                outcomes.append(response.json()["status"])
                if len(outcomes) == 1:
                    raise OSError("simulated lost acknowledgement")
                return response.status_code, response.content
            if url == RELAY:
                alerts.append(json.loads(body))
                return 200, b""
            if url == HEARTBEAT:
                beats.append(json.loads(body))
                return 200, b""
            self.fail("Unexpected network destination")

        def cycle(offset):
            stamp = int((self.now + timedelta(seconds=offset)).timestamp())
            with patch.dict(collector.os.environ, {"IW11_CDN_PROBE_URL": "", "IW11_CDN_PROBE_SHA256": ""}), \
                 patch.object(collector, "http", side_effect=http), patch.object(collector.time, "time", return_value=stamp):
                return collector.run_cycle(db, environment="dev", source="availability",
                    origin=ORIGIN, secret=SECRET, webhook=RELAY, heartbeat=HEARTBEAT)

        first = cycle(-100)
        self.assertEqual(first["pending_count"], 1)
        self.assertTrue(first["heartbeat_ok"])
        self.assertEqual(HealthObservation.objects.count(), 2)
        self.assertFalse(SystemIncident.objects.exists())
        self.assertTrue(cycle(-70)["spool_drained"])
        self.assertEqual(outcomes, ["accepted", "duplicate", "accepted"])
        self.assertEqual(HealthObservation.objects.count(), 4)
        self.assertEqual(dict(SystemIncident.objects.values_list("dependency", "severity")),
            {"platform.public_live": "sev1", "platform.public_ready": "sev2"})
        for item in SystemIncident.objects.all():
            with self.assertRaises(ValueError):
                incidents.transition(self.admin, None, item.pk, "resolve")
        health = 200
        self.assertTrue(cycle(-40)["spool_drained"])
        self.assertEqual(SystemIncident.objects.filter(status="detected").count(), 2)
        self.assertTrue(cycle(-10)["spool_drained"])
        self.assertEqual(SystemIncident.objects.filter(status="recovery_verification").count(), 2)
        self.assertEqual(HealthObservation.objects.count(), 8)
        self.assertEqual(len(alerts), 4)
        self.assertEqual(len(beats), 4)
        run.refresh_from_db()
        self.assertEqual(run.status, "running")
        self.assertEqual(MonitoringLease.objects.get(key="system").token, token)
        for item in SystemIncident.objects.all():
            incidents.transition(self.admin, None, item.pk, "resolve")
            incidents.transition(self.admin, None, item.pk, "close")
        latest = DependencyHealthState.objects.get(pk="platform.public_live").observation
        contract = next(c for c in registry() if c.key == latest.dependency)
        self.assertEqual(display_status(contract, latest, self.now), "healthy")
        self.assertEqual(display_status(contract, latest, self.now+timedelta(seconds=180)), "stale")

    def test_provider_pressure_unknown_and_hysteresis(self):
        key = "platform.database_pool"

        def submit(offset, used=None, limit=100, status="observed", extra=None, signal=key):
            metrics = {} if used is None else {"used_connections": used, "connection_limit": limit}
            metrics.update(extra or {})
            return self.post(self.envelope("provider", [collector.row(signal, status, metrics)], offset),
                "provider", PROVIDER)

        self.assertEqual(submit(-130, 0, 0).status_code, 400)
        self.assertEqual(submit(-130, 101).status_code, 400)
        self.assertEqual(submit(-130, 90, extra={"cluster_connection_limit": 1000}).status_code, 400)
        self.assertEqual(submit(-130, 90, signal="platform.host_cpu").status_code, 400)
        self.assertEqual(HealthObservation.objects.count(), 0)
        for offset, value in ((-120, 90), (-100, 95), (-80, 92)):
            self.assertEqual(submit(offset, value).status_code, 200)
        item = SystemIncident.objects.get(dependency=key)
        self.assertEqual((item.severity, item.status), ("sev3", "detected"))
        self.assertEqual(submit(-110, 10).status_code, 200)
        self.assertEqual(DependencyHealthState.objects.get(pk=key).observation.metrics["used_connections"], 92)
        self.assertEqual(submit(-60, 80).status_code, 200)
        self.assertEqual(submit(-50, status="unavailable").status_code, 200)
        self.assertEqual(submit(-40, 75).status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.status, "detected")
        with self.assertRaises(ValueError):
            incidents.transition(self.admin, None, item.pk, "resolve")
        self.assertEqual(submit(-20, 80).status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.status, "recovery_verification")
        incidents.transition(self.admin, None, item.pk, "resolve")
        incidents.transition(self.admin, None, item.pk, "close")
        self.assertEqual(SystemIncident.objects.count(), 1)

    def test_rotation_preserves_idempotency_and_old_credential_is_rejected(self):
        body = self.envelope("availability", [collector.row("platform.public_live", "healthy")], -30)
        self.assertEqual(self.post(body, "availability", SECRET).json(), {"status": "accepted"})
        with override_settings(IW11_EXTERNAL_AVAILABILITY_SECRET=ROTATED):
            self.assertEqual(self.post(body, "availability", SECRET).status_code, 403)
            self.assertEqual(self.post(body, "availability", ROTATED).json(), {"status": "duplicate"})
            self.assertEqual(self.post(body, "provider", PROVIDER).status_code, 400)
            new = self.envelope("availability", [collector.row("platform.public_live", "healthy")], -10)
            self.assertEqual(self.post(new, "availability", ROTATED).json(), {"status": "accepted"})
        self.assertEqual(HealthObservation.objects.count(), 2)

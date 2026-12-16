from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from . import monitoring_engine as engine
from .monitoring_contracts import registry, display_status
from .models import DependencyHealthState, HealthObservation, MonitoringLease, MonitoringRun


@override_settings(IW11_MONITORING_ENABLED=False, IW11_MONITOR_RETENTION_DAYS=30,
                   GALLERY_STORAGE_BACKEND="local", IW11_APPLICATION_PROBE_PORT=0, IW11_QUEUE_OBSERVATION_ENABLED=False,
                   IW10_WORKER_OBSERVATION_ENABLED=False)
class MonitoringFoundationTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email="iw11-admin@example.invalid", password="test-pass-123")
        self.client.force_login(self.admin)

    def test_get_and_post_never_probe_or_publish(self):
        url = reverse("internal_ops:system")
        with patch.object(engine, "_probe") as probe:
            with CaptureQueriesContext(connection) as captured:
                response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Unavailable")
            self.assertLessEqual(len(captured), 20)
            with patch("apps.internal_ops.monitoring_engine.timezone.now", return_value=timezone.now()):
                self.assertEqual(self.client.post(url, {"action": "run_checks"}).status_code, 302)
                self.assertEqual(self.client.post(url, {"action": "run_checks"}).status_code, 302)
            probe.assert_not_called()
        self.assertEqual(MonitoringRun.objects.count(), 1)
        self.assertEqual(HealthObservation.objects.count(), 0)

    def test_fencing_and_duplicate_claim(self):
        run = engine.request_run("manual", key="manual:test")
        token = engine.claim(run.pk)
        self.assertIsNotNone(token)
        self.assertIsNone(engine.claim(run.pk))
        other = engine.request_run("manual", key="manual:other")
        self.assertIsNone(engine.claim(other.pk))
        MonitoringLease.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        replacement = engine.claim(other.pk)
        self.assertIsNotNone(replacement)
        self.assertIsNone(engine.publish(run.pk, token, []))
        run.refresh_from_db()
        self.assertEqual(run.status, "failed")
        self.assertEqual(run.error_code, "lease_expired")
        self.assertEqual(engine.publish(other.pk, replacement, []), [])

    def test_persisted_checks_and_staleness(self):
        run = engine.request_run("manual", key="manual:test")
        with patch.object(engine.legacy, "_check_celery_broker"):
            engine.execute(run.pk)
        self.assertEqual(HealthObservation.objects.count(), len([c for c in registry() if not c.external_source]))
        self.assertEqual(DependencyHealthState.objects.count(), len([c for c in registry() if not c.external_source]))
        row = DependencyHealthState.objects.get(pk="platform.gallery_storage").observation
        self.assertEqual(row.status, "not_configured")
        self.assertIsNone(row.latency_ms)
        database = DependencyHealthState.objects.get(pk="platform.database").observation
        contract = registry()[0]
        self.assertEqual(display_status(contract, database, database.observed_at), "healthy")
        self.assertEqual(display_status(contract, database, database.observed_at + timedelta(seconds=contract.freshness)), "stale")
        self.assertContains(self.client.get(reverse("internal_ops:system")), "Healthy")
        self.assertEqual(engine.execute(run.pk), [])
        self.assertEqual(HealthObservation.objects.count(), len([c for c in registry() if not c.external_source]))

    def test_retention_preserves_latest_and_running(self):
        now = timezone.now()
        contract = registry()[0]
        for key, days in (("old", 40), ("latest", 35)):
            run = engine.request_run("command", key=key)
            token = engine.claim(run.pk)
            engine.publish(run.pk, token, [(contract, now - timedelta(days=days), "healthy", 2, "")])
            MonitoringRun.objects.filter(pk=key).update(finished_at=now - timedelta(days=days))
        self.assertEqual(engine.prune(now=now), (1, 1))
        self.assertTrue(MonitoringRun.objects.filter(pk="latest").exists())
        self.assertEqual(HealthObservation.objects.count(), 1)

    def test_out_of_order_observation_does_not_replace_latest(self):
        contract = registry()[0]
        now = timezone.now()
        for key, stamp, status in (("new", now, "healthy"), ("old", now-timedelta(seconds=1), "unhealthy")):
            run = engine.request_run("command", key=key)
            engine.publish(run.pk, engine.claim(run.pk), [(contract, stamp, status, 2, "")])
        self.assertEqual(DependencyHealthState.objects.get(pk=contract.key).observation.status, "healthy")


@skipUnlessDBFeature("has_select_for_update")
class MonitoringConcurrencyTests(TransactionTestCase):
    def test_two_concurrent_workers_only_one_claims_and_publishes(self):
        run = engine.request_run("manual", key="manual:concurrent")
        barrier = Barrier(2, timeout=10)

        def worker():
            try:
                barrier.wait()
                return engine.claim(run.pk)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            tokens = [f.result(timeout=30) for f in futures]
        winners = [token for token in tokens if token is not None]
        self.assertEqual(len(winners), 1)
        contract = registry()[0]
        reading = (contract, timezone.now(), "healthy", 1, "")
        self.assertIsNotNone(engine.publish(run.pk, winners[0], [reading]))
        self.assertIsNone(engine.publish(run.pk, winners[0], [reading]))
        self.assertEqual(HealthObservation.objects.filter(run=run).count(), 1)
        self.assertEqual(MonitoringLease.objects.count(), 1)

from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.ai_engine.models import WorkerObservation
from . import monitoring_dependencies as deps, monitoring_engine as engine
from .monitoring_contracts import registry, display_status, safe_metrics
from .models import DependencyHealthState, HealthObservation, MonitoringHeartbeat, MonitoringRun


def contract(key):
    return next(c for c in registry() if c.key == key)


@override_settings(IW11_APPLICATION_PROBE_PORT=0, IW11_QUEUE_OBSERVATION_ENABLED=False,
                   IW10_WORKER_OBSERVATION_ENABLED=True, CELERY_DEDICATED_QUEUES_ENABLED=False,
                   GALLERY_STORAGE_BACKEND="local")
class DependencyMonitoringTests(TestCase):
    def test_worker_reuses_existing_observation_and_preserves_freshness(self):
        stamp = timezone.now() - timedelta(minutes=6)
        WorkerObservation.objects.create(pk=1, observed_at=stamp, status="observed",
            responding_workers=2, default_queue_workers=1, dedicated_queues=False)
        c = contract("platform.worker_responses")
        row = engine._probe(c)
        self.assertEqual(row[2], "observed")
        self.assertEqual(row[5], {"responding_workers": 2, "default_queue_workers": 1})
        run = engine.request_run("command", key="worker-source")
        engine.publish(run.pk, engine.claim(run.pk), [row])
        observed = DependencyHealthState.objects.get(pk=c.key).observation
        self.assertEqual(observed.source_observed_at, stamp)
        self.assertEqual(display_status(c, observed, timezone.now()), "stale")
        WorkerObservation.objects.update(status="unavailable", responding_workers=None, default_queue_workers=None)
        self.assertEqual(engine._probe(c)[2], "unavailable")

    @override_settings(IW11_QUEUE_OBSERVATION_ENABLED=True, CELERY_DEDICATED_QUEUES_ENABLED=True,
        CELERY_BROKER_TRANSPORT_OPTIONS={"visibility_timeout": 3600}, CELERY_TASK_DEFAULT_QUEUE="celery",
        CELERY_BROKER_URL="redis://127.0.0.1:6379/0")
    def test_ready_queue_lengths_are_bounded_and_include_priorities(self):
        with patch.object(deps.Redis, "from_url") as factory:
            client = factory.return_value
            pipe = client.pipeline.return_value.__enter__.return_value
            pipe.execute.return_value = [0, 1, 2, 3] * 4
            status, values, _, _ = deps.queue_backlog()
            self.assertEqual(status, "observed")
            self.assertEqual(values, dict(default_ready=6, automation_ready=6, media_ready=6, visual_ready=6))
            self.assertEqual(pipe.llen.call_count, 16)
            pipe.llen.assert_any_call("celery\x06\x163")
            client.close.assert_called_once()
        with override_settings(CELERY_BROKER_TRANSPORT_OPTIONS={"global_keyprefix": "other:"}):
            with patch.object(deps.Redis, "from_url") as factory:
                self.assertEqual(deps.queue_backlog()[0], "unavailable")
                factory.assert_not_called()

    @override_settings(IW11_APPLICATION_PROBE_PORT=8080, PUBLIC_BASE_URL="https://lumispixel.example")
    def test_loopback_application_probe_never_follows_redirect_or_reads_large_body(self):
        with patch.object(deps.http.client, "HTTPConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"status":"ok"}'
            self.assertEqual(deps.application_http()[0], "healthy")
            factory.assert_called_with("127.0.0.1", 8080, timeout=2)
            response.read.assert_called_with(257)
            response.status = 302
            self.assertEqual(deps.application_http()[0], "unavailable")
            response.status = 200
            response.read.return_value = b"x"*257
            self.assertEqual(deps.application_http()[0], "unavailable")

    def test_database_activity_reports_separate_denominators(self):
        status, values, _, _ = deps.database_activity()
        if connection.vendor == "postgresql":
            self.assertEqual(status, "observed")
            self.assertGreaterEqual(values["database_sessions"], 1)
            self.assertGreater(values["cluster_connection_limit"], 0)
            self.assertNotIn("pool_utilization", values)
        else:
            self.assertEqual(status, "unavailable")

    def test_scheduler_no_heartbeat_and_stale_source(self):
        self.assertEqual(deps.scheduler_heartbeat()[0], "unavailable")
        deps.record_dispatcher_heartbeat()
        stamp = MonitoringHeartbeat.objects.get(pk="dispatcher").observed_at
        self.assertEqual(deps.scheduler_heartbeat()[2], stamp)
        self.assertEqual(deps.scheduler_heartbeat()[0], "observed")

    def test_no_activity_is_not_healthy_and_provider_gaps_explicit(self):
        self.assertEqual(deps.ai_processing()[0], "unavailable")
        self.assertEqual(deps.email_delivery()[0], "unavailable")
        for key in ("platform.queue_age", "platform.application_errors"):
            self.assertEqual(engine._probe(contract(key))[2], "unavailable")
        with override_settings(IW11_EXTERNAL_AVAILABILITY_SECRET="", IW11_EXTERNAL_PROVIDER_SECRET=""):
            for key in ("platform.cdn_delivery", "platform.database_pool"):
                self.assertEqual(engine._probe(contract(key))[2], "not_configured")
        self.assertEqual(safe_metrics(contract("platform.worker_responses"), {"responding_workers": 0,
                         "default_queue_workers": True, "private": "secret"}), {"responding_workers": 0})

    def test_observed_metric_has_no_fake_latency_and_unknown_metrics_are_discarded(self):
        c = contract("platform.worker_responses")
        stamp = timezone.now()
        run = engine.request_run("command", key="metrics-test")
        engine.publish(run.pk, engine.claim(run.pk), [(c, stamp, "observed", None, "",
            {"responding_workers": 1, "private": "secret"}, stamp)])
        row = HealthObservation.objects.get(run=run)
        self.assertEqual(row.metrics, {"responding_workers": 1})
        self.assertIsNone(row.latency_ms)


    def test_monitor_run_samples_do_not_retimestamp_old_outcomes(self):
        now = timezone.now()
        MonitoringRun.objects.create(key="old:failure", kind="command", status="failed",
            requested_at=now-timedelta(hours=1), finished_at=now-timedelta(hours=1))
        self.assertEqual(deps.monitor_outcomes()[0], "unavailable")
        stamp = now-timedelta(minutes=2)
        MonitoringRun.objects.create(key="recent:failure", kind="command", status="failed",
            requested_at=stamp, finished_at=stamp)
        status, metrics, source_at, _ = deps.monitor_outcomes()
        self.assertEqual(status, "observed")
        self.assertEqual(metrics, {"sample_runs": 1, "failed_runs": 1, "partial_runs": 0})
        self.assertEqual(source_at, stamp)

    def test_collection_error_is_partial_and_never_persists_exception(self):
        c = contract("platform.database_activity")
        with patch.dict(deps.ADAPTERS, {c.key: lambda: (_ for _ in ()).throw(RuntimeError("private secret"))}):
            row = engine._probe(c)
        self.assertEqual(row[2], "unavailable")
        run = engine.request_run("command", key="collection-error")
        engine.publish(run.pk, engine.claim(run.pk), [row])
        run.refresh_from_db()
        self.assertEqual(run.status, "partial")
        self.assertEqual(run.error_code, "collection_failed")
        self.assertEqual(HealthObservation.objects.get(run=run).reason, "collection_failed")


    @override_settings(GALLERY_STORAGE_BACKEND="b2")
    def test_b2_outage_is_independent_evidence_and_sanitized(self):
        c = contract("platform.gallery_storage")
        with patch.object(engine.legacy, "_check_gallery_storage", side_effect=RuntimeError("private provider credential")):
            row = engine._probe(c)
        self.assertEqual(row[2], "unhealthy")
        run = engine.request_run("command", key="b2-isolated")
        engine.publish(run.pk, engine.claim(run.pk), [row])
        observed = HealthObservation.objects.get(run=run)
        self.assertEqual(observed.reason, "probe_failed")
        self.assertNotIn("credential", str(observed.metrics))

    @override_settings(IW11_REDIS_CAPACITY_ENABLED=True, CELERY_BROKER_URL="redis://127.0.0.1:6379/0")
    def test_redis_memory_has_no_fabricated_limit(self):
        with patch.object(deps.Redis, "from_url") as factory:
            client = factory.return_value
            client.info.return_value = {"used_memory": 100, "maxmemory": 0}
            self.assertEqual(deps.redis_memory()[1], {"used_bytes":100})
            client.info.return_value = {"used_memory": 100, "maxmemory": 200}
            self.assertEqual(deps.redis_memory()[1], {"used_bytes":100, "limit_bytes":200})
            client.info.assert_called_with("memory")
            self.assertEqual(client.close.call_count, 2)

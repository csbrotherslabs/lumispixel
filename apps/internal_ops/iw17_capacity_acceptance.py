"""Explicit, bounded local PostgreSQL HTTP workload; never a deployment load target."""
import http.client
import os
import platform
import sys
from datetime import timedelta
from time import perf_counter
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from django.conf import settings
from django.core.cache import caches
from django.db import connection, connections
from django.test import Client, LiveServerTestCase, override_settings
from django.urls import reverse

from apps.billing.models import Plan
from .intelligence_contracts import Period
from .iw3_fixtures import assert_test_database
from .iw17_performance_acceptance import (
    EnterpriseReadFixture, SCENARIOS, User, connection_snapshot, emit,
)
from .iw17_attribution import HEADER, PhaseSample, capacity_disposition, decode_timing, phase_summary
from .iw17_workload import Operation, PROFILES, connection_timing_summary, run_stage, workload
from .models import Department, InternalAuditEvent
from .reporting.models import ReportRequest
from .reporting.services import request_report


def capacity_snapshot():
    result = connection_snapshot()
    with connection.cursor() as cursor:
        # Only count aggregate client backends across the isolated cluster.
        cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE backend_type = 'client backend'")
        result["cluster_client_backends"] = cursor.fetchone()[0]
        if os.environ.get("IW17_CAPACITY_PROFILE") in ("attribution", "connection_reuse", "iw18_multiprocess"):
            # Coarse activity counts only: no query text, PID, session details,
            # database names, or individual wait-event names leave this query.
            cursor.execute("""
                SELECT CASE
                    WHEN wait_event_type IS NULL THEN 'active_no_reported_wait'
                    WHEN wait_event_type = 'Lock' THEN 'lock'
                    WHEN wait_event_type = 'LWLock' THEN 'lwlock'
                    WHEN wait_event_type = 'IO' THEN 'io'
                    WHEN wait_event_type = 'Client' THEN 'client'
                    ELSE 'other_wait' END AS category, count(*)
                FROM pg_stat_activity
                WHERE datname = current_database() AND backend_type = 'client backend'
                    AND state = 'active' AND pid <> pg_backend_pid()
                GROUP BY 1
            """)
            result["active_wait_categories"] = dict(cursor.fetchall())
    return result


def rss_peak_bytes():
    try:
        import resource
    except ImportError:
        return None
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value * 1024


class CapacityWorkload(EnterpriseReadFixture):
    def run_bounded_mixed_workload(self, server_url, *, multiprocess=False):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        self.assertEqual(settings.CELERY_BROKER_URL, "memory://")
        self.assertEqual(settings.USER_UPLOAD_STORAGE_BACKEND, "local")
        self.assertEqual(settings.EMAIL_BACKEND, "django.core.mail.backends.locmem.EmailBackend")
        profile = os.environ.get("IW17_CAPACITY_PROFILE", "smoke")
        self.assertIn(profile, PROFILES, "Unknown workload profile")
        stages = PROFILES[profile]
        self.assertEqual(profile == "iw18_multiprocess", multiprocess,
                         "Multiprocess profile requires the explicit Gunicorn test")
        origin = urlsplit(server_url)
        self.assertEqual(origin.scheme, "http")
        self.assertEqual(origin.hostname, "127.0.0.1")
        self.assertIsNotNone(origin.port)
        # Transactional live server: all seeds committed and visible to independent
        # request connections. No TestCase outer transaction or unsafe sharing.
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        Department.objects.get_or_create(code="customer-support", defaults={"name": "Customer Support"})
        self.setup_actors()
        self.population = 10000 if profile == "extended" else 1000
        self.seed(0, self.population)
        paths = {}
        for name, route, kwargs, params, *_ in SCENARIOS:
            paths[name] = reverse("internal_ops:" + route, kwargs=kwargs)
            if params:
                paths[name] += "?" + urlencode(params)
        ops = workload([(item[0], item[-2]) for item in SCENARIOS])
        # One service-level report admission per pass: shared idempotency token
        # per stage; no generation, scheduling, publication or provider contact.
        ops += (Operation("admin", "report_admission", 0),)
        self.assertEqual(len({op.scenario for op in ops if op.role == "admin"}), len(SCENARIOS) + 1)
        cookies = {}
        for index in range(max(stage.workers for stage in stages)):
            for role, user in (("admin", self.admin), ("support", self.support)):
                client = Client()
                client.force_login(user)
                cookies[index, role] = settings.SESSION_COOKIE_NAME + "=" + client.cookies[settings.SESSION_COOKIE_NAME].value

        emit("IW17_CAPACITY_ENV", {
            "profile": profile, "population": self.population, "python": platform.python_version(),
            "platform": sys.platform, "cache_backend": caches["default"].__class__.__name__,
            "database": connection.vendor, "mode": ("local_gunicorn_http_and_report_admission" if multiprocess else
                     "local_threaded_wsgi_http_and_report_admission"),
            "operations_per_pass": len(ops), "process_peak_rss_bytes": rss_peak_bytes(),
            "http_transport": "ipv4_numeric_loopback_fresh_connection",
            "phase_attribution": profile in ("attribution", "iw18_multiprocess"),
            "connections": capacity_snapshot()})
        failures = []
        stage_results = []
        ramp_stopped = False
        for stage in stages:
            if ramp_stopped and stage.name not in ("recovery",):
                skipped = {"stage": stage.name, "state": "not_attempted_after_stop"}
                stage_results.append(skipped)
                emit("IW17_CAPACITY_STAGE", skipped)
                continue
            token = uuid4()
            period = Period(self.end - timedelta(days=1), self.end)
            # One list per worker; only that worker writes to it. Summarize
            # after all workers have drained, without changing full latency.
            connect_samples = [[] for _ in range(stage.workers)]
            phase_samples = [[] for _ in range(stage.workers)]

            def request(index, op):
                if op.scenario == "report_admission":
                    try:
                        assert_test_database()
                        actor = User.objects.get(pk=self.admin.pk)
                        request_report(actor, "GR01", period, token=token, format="csv")
                        return "ok"
                    finally:
                        connections.close_all()
                # Direct loopback connection; no redirects or environment proxy,
                # no externally supplied URLs. Each worker has its own session.
                conn = http.client.HTTPConnection(origin.hostname, origin.port, timeout=15)
                try:
                    connect_start = perf_counter()
                    conn.connect()
                    tcp_ms = (perf_counter() - connect_start) * 1000
                    connect_samples[index].append(tcp_ms)
                    conn.request("GET", paths[op.scenario], headers={"Cookie": cookies[index, op.role]})
                    response = conn.getresponse()
                    headers_ms = (perf_counter() - connect_start) * 1000
                    status = response.status
                    cache_control = response.getheader("Cache-Control", "")
                    # Include full response transfer time, discard body, bound memory.
                    remaining = 4 * 1024 * 1024
                    while True:
                        chunk = response.read(min(65536, remaining + 1))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        if remaining < 0:
                            return "response_too_large"
                    total_ms = (perf_counter() - connect_start) * 1000
                    if status != op.expected:
                        return f"http_unexpected_{status}"
                    if status == 200 and "no-store" not in cache_control.lower():
                        return "missing_no_store"
                    if profile in ("attribution", "iw18_multiprocess"):
                        try:
                            timing = decode_timing(response.getheader(HEADER))
                        except ValueError:
                            return "missing_or_invalid_attribution"
                        phase_samples[index].append(PhaseSample(op.role, op.scenario,
                            total_ms, tcp_ms, headers_ms, 4 * 1024 * 1024 - remaining, timing))
                    return "ok"
                finally:
                    conn.close()

            result = run_stage(stage, ops, request, capacity_snapshot)
            result["process_peak_rss_bytes"] = rss_peak_bytes()
            result["http_connect_timing"] = connection_timing_summary(
                [ms for worker in connect_samples for ms in worker])
            if profile in ("attribution", "iw18_multiprocess"):
                result["phase_attribution"] = phase_summary(
                    [sample for worker in phase_samples for sample in worker])
                attributed = sum(row["samples"] for row in result["phase_attribution"])
                successful_http = result.get("http_200", 0) + result.get("http_expected_403", 0)
                result["phase_coverage_complete"] = (attributed == successful_http)
                if not result["phase_coverage_complete"]:
                    failures.append(stage.name)
                    ramp_stopped = True
            if result["state"] == "measured":
                admission = next((row for row in result["operations"]
                                  if row["scenario"] == "report_admission"), None)
                if admission and admission["attempted"] > admission["unexpected"]:
                    rows = ReportRequest.objects.filter(owner=self.admin, token=token)
                    unique = rows.count() == 1 and InternalAuditEvent.objects.filter(
                        action="iw15.report.request", target_id=str(rows.get().pk)).count() == 1
                    result["report_admission_unique"] = unique
                    if not unique:
                        failures.append(stage.name)
                        ramp_stopped = True
                result["observed_budget_breaches"] = [
                    row["role"] + "/" + row["scenario"] for row in result["operations"]
                    if row["budget_observation"] == "exceeded"]
                result["budget_sample_coverage"] = sum(
                    row["budget_observation"] in ("within", "exceeded") for row in result["operations"])
                result["budget_complete"] = result["budget_sample_coverage"] == sum(
                    op.budget_ms is not None for op in set(ops))
                if not result["attempted"] or result["unexpected"] or result["headroom_stop"]:
                    failures.append(stage.name)
                    ramp_stopped = True
                if profile in ("smoke", "qualification", "attribution", "iw18_multiprocess") and not stage.seconds and not ramp_stopped:
                    if result["attempted"] != stage.workers * stage.rounds * len(ops):
                        failures.append(stage.name)
                        ramp_stopped = True
                if profile in ("qualification", "iw18_multiprocess") and (not result["budget_complete"] or
                        (stage.seconds and not result["duration_reached"])):
                    failures.append(stage.name)
                    ramp_stopped = True
                # Tail latency saturation is an observation, not a relaxed B
                # threshold; stop escalating and make the recovery observation.
                if result["observed_budget_breaches"] and stage.name != "recovery":
                    ramp_stopped = True
            else:
                # An unrun profile is not a passing capacity measurement.
                ramp_stopped = True
                if stage.name in ("baseline", "recovery") or profile in ("smoke", "qualification", "attribution", "iw18_multiprocess"):
                    failures.append(stage.name)
            result["validation_failed"] = stage.name in failures
            stage_results.append(result)
            emit("IW17_CAPACITY_STAGE", result)
        emit("IW17_CAPACITY_DISPOSITION", capacity_disposition(stage_results, [s.name for s in stages]))
        self.assertEqual(failures, [], "Unexpected outcomes or insufficient smoke/recovery capacity")



@override_settings(SECURE_SSL_REDIRECT=False, MIDDLEWARE=[
    "apps.internal_ops.iw17_attribution.IsolatedTimingMiddleware", *settings.MIDDLEWARE])
class EnterpriseCapacityAcceptance(CapacityWorkload, LiveServerTestCase):
    # Avoid hostname resolution / IPv6-to-IPv4 fallback on Windows.
    host = "127.0.0.1"

    def test_bounded_mixed_workload(self):
        self.run_bounded_mixed_workload(self.live_server_url)

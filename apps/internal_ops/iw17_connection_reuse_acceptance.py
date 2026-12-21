"""Explicit local WSGI contrast: fresh vs worker-local Django DB connection reuse.

No HTTP socket or provider traffic; request/response middleware, authorization,
views, rendering and WSGI request lifecycle remain real. Not a production SLO.
"""
import os
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.conf import settings
from django.core.handlers.wsgi import WSGIHandler
from django.db import connection, connections
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from apps.billing.models import Plan
from .intelligence_contracts import Period
from .iw3_fixtures import assert_test_database
from .iw17_attribution import direct_request, phase_summary
from .iw17_capacity_acceptance import capacity_snapshot
from .iw17_performance_acceptance import EnterpriseReadFixture, SCENARIOS, User, emit
from .iw17_workload import Operation, Stage, run_stage, workload
from .models import Department, InternalAuditEvent
from .reporting.models import ReportRequest
from .reporting.services import request_report


@override_settings(SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["127.0.0.1"],
    MIDDLEWARE=["apps.internal_ops.iw17_attribution.IsolatedTimingMiddleware", *settings.MIDDLEWARE])
class EnterpriseConnectionReuseAcceptance(EnterpriseReadFixture, TransactionTestCase):
    @patch.dict(os.environ, {"IW17_CAPACITY_PROFILE": "connection_reuse"})
    def test_matched_connection_lifecycle(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        self.assertIsNone(connection.settings_dict["CONN_MAX_AGE"])
        self.assertTrue(connection.settings_dict["CONN_HEALTH_CHECKS"])
        self.assertEqual(settings.CELERY_BROKER_URL, "memory://")
        self.assertEqual(settings.USER_UPLOAD_STORAGE_BACKEND, "local")
        self.assertEqual(settings.EMAIL_BACKEND, "django.core.mail.backends.locmem.EmailBackend")
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        Department.objects.get_or_create(code="customer-support", defaults={"name": "Customer Support"})
        self.setup_actors()
        self.population = 1000
        self.seed(0, self.population)
        paths = {}
        for name, route, kwargs, params, *_ in SCENARIOS:
            paths[name] = reverse("internal_ops:"+route, kwargs=kwargs)
            if params:
                paths[name] += "?"+urlencode(params)
        operations = workload([(item[0], item[-2]) for item in SCENARIOS])
        operations += (Operation("admin", "report_admission", 0),)
        workers = 12
        cookies = {}
        for index in range(workers):
            for role, user in (("admin", self.admin), ("support", self.support)):
                client = Client()
                client.force_login(user)
                cookies[index, role] = settings.SESSION_COOKIE_NAME+"="+client.cookies[settings.SESSION_COOKIE_NAME].value
        app = WSGIHandler()
        # Two matched passes per condition, order counterbalanced to reduce
        # warm-cache/order bias. Same work mix, same actors and seed.
        for name, fresh in (("fresh_a", True), ("reuse_a", False),
                            ("reuse_b", False), ("fresh_b", True)):
            token = uuid4()
            period = Period(self.end-timedelta(days=1), self.end)
            per_worker = [[] for _ in range(workers)]
            def request(index, op):
                if fresh:
                    connections.close_all()
                if op.scenario == "report_admission":
                    actor = User.objects.get(pk=self.admin.pk)
                    request_report(actor, "GR01", period, token=token, format="csv")
                    return "ok"
                outcome, sample = direct_request(app, paths[op.scenario], cookies[index, op.role], op)
                if sample is not None:
                    per_worker[index].append(sample)
                return outcome

            result = run_stage(Stage(name, workers, 1), operations, request,
                               capacity_snapshot, worker_cleanup=connections.close_all)
            samples = [sample for worker in per_worker for sample in worker]
            new_connections = sum(sample.server["connections"] for sample in samples)
            emit("IW17_CONNECTION_CONTRAST", {**result, "mode": "direct_wsgi_not_http",
                "fresh_connection_before_each_operation": fresh,
                "observed_new_read_connections": new_connections,
                "phase_attribution": phase_summary(samples)})
            self.assertEqual(result["state"], "measured", name)
            self.assertEqual(result["unexpected"], 0, name)
            self.assertFalse(result["headroom_stop"], name)
            self.assertEqual(result["attempted"], workers*len(operations), name)
            self.assertEqual(len(samples), result["http_200"]+result["http_expected_403"], name)
            if fresh:
                self.assertEqual(new_connections, len(samples), name)
            else:
                self.assertLessEqual(new_connections, workers, name)
            rows = ReportRequest.objects.filter(owner=self.admin, token=token)
            self.assertEqual(rows.count(), 1, name)
            self.assertEqual(InternalAuditEvent.objects.filter(
                action="iw15.report.request", target_id=str(rows.get().pk)).count(), 1, name)
            self.assertLessEqual(result["after"]["test_database_client_backends"],
                                 result["before"]["test_database_client_backends"], name)
            emit("IW17_CONNECTION_CONTRAST_VALIDATED", {"stage": name, "report_admission_unique": True, "drained": True})

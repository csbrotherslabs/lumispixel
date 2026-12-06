"""Connection experiment contracts; no real connection or socket needed."""
import io
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from apps.core.management.commands import profile_public_connection_reuse as profiler
from scripts.profile_public_http import CATALOG_DB_COUNTS, CATALOG_DB_TIMINGS


class PublicConnectionReuseTests(SimpleTestCase):
    def test_document_closes_response_and_reports_only_sanitized_metrics(self):
        # A normal iterable response with close(), like Django HttpResponse.
        class Response:
            streaming = False
            close = Mock()

            def __iter__(self):
                yield b''.join(
                    b'<article data-pricing-plan="' + code + b'"></article>'
                    for code in (b"free", b"pro", b"studio", b"enterprise")
                ) + b"private-value"

        response = Response()
        header = ('app;dur=70, db;dur=4, db-count;desc="4", '
                  'authentication;dur=0.01, pricing;dur=40, page_render;dur=65, '
                  'pricing_read;dur=39, pricing_format;dur=0.1, ')
        header += ", ".join(
            [f"{key};dur=0" for key in sorted(CATALOG_DB_TIMINGS)] +
            [f'{key};desc="{4 if key == "pricing_sql_count" else 0}"'
             for key in sorted(CATALOG_DB_COUNTS)]
        )

        def handler(environ, start_response):
            self.assertEqual(environ["REQUEST_METHOD"], "GET")
            self.assertEqual(environ["PATH_INFO"], "/")
            self.assertNotIn("HTTP_COOKIE", environ)
            self.assertFalse(environ["wsgi.multithread"])
            start_response("200 OK", [("Content-Type", "text/html"),
                                     ("Server-Timing", header),
                                     ("Set-Cookie", "private-cookie")])
            return response

        row = profiler.sample_document(handler, "/")
        response.close.assert_called_once()
        self.assertEqual(row["db_queries"], 4)
        self.assertEqual(row["pricing_sql_count"], 4)
        self.assertNotIn("private", json.dumps(row))

        def bad_handler(environ, start_response):
            start_response("404 Not Found", [])
            return response

        with self.assertRaises(CommandError):
            profiler.sample_document(bad_handler, "/")
        self.assertEqual(response.close.call_count, 2)

    def test_scenario_retention_and_route_order(self):
        db = Mock()
        db.settings_dict = {"CONN_MAX_AGE": 0}
        db.connection = None

        def measure(handler, path):
            retained = db.settings_dict["CONN_MAX_AGE"] > 0
            db.connection = object() if retained else None
            return {"status": 200, "app_ms": 10, "pricing_connect_count": 0}

        with patch.object(profiler, "sample_document", side_effect=measure) as sample:
            report = profiler.run_scenario(object(), db, max_age=60, count=3)
        self.assertEqual([call.args[1] for call in sample.call_args_list],
                         list(profiler.ROUTES) * 3)
        self.assertEqual(db.close.call_count, 2)
        self.assertEqual(report["routes"]["/"]["median"]["connection_retained"], 1)
        self.assertEqual(report["routes"]["/"]["subsequent_median"]["app_ms"], 10)
        self.assertEqual(len(report["routes"]["/"]["samples"]), 3)

    @override_settings(DEBUG=False)
    def test_rejects_production(self):
        with self.assertRaisesRegex(CommandError, "DEBUG"):
            profiler.Command().handle(samples=5, configured_pool=False)

    @override_settings(DEBUG=True, DB_TRANSACTION_POOLING=False)
    def test_restores_connection_age_on_failure(self):
        db = SimpleNamespace(
            vendor="postgresql", in_atomic_block=False, close=Mock(),
            settings_dict={"CONN_MAX_AGE": 17, "CONN_HEALTH_CHECKS": True,
                           "OPTIONS": {}},
        )
        with patch.object(profiler, "connection", db), patch.object(
            profiler, "WSGIHandler", return_value=object()
        ), patch.object(profiler, "sample_document", side_effect=RuntimeError("private DSN")):
            with self.assertRaisesRegex(CommandError, "^Connection experiment failed: RuntimeError\\.$"):
                profiler.Command().handle(samples=3, configured_pool=False)
        self.assertEqual(db.settings_dict["CONN_MAX_AGE"], 17)
        self.assertEqual(db.close.call_count, 2)

    @override_settings(DEBUG=True, DB_TRANSACTION_POOLING=True)
    def test_pool_requires_explicit_opt_in_and_safe_configuration(self):
        db = SimpleNamespace(vendor="postgresql", in_atomic_block=False,
                             settings_dict={"CONN_MAX_AGE": 0, "OPTIONS": {}})
        with patch.object(profiler, "connection", db):
            with self.assertRaisesRegex(CommandError, "explicitly pass --configured-pool"):
                profiler.Command().handle(samples=3, configured_pool=False)
            with self.assertRaisesRegex(CommandError, "safeguards"):
                profiler.Command().handle(samples=3, configured_pool=True)

    @override_settings(DEBUG=True, DB_TRANSACTION_POOLING=False)
    def test_runs_both_modes_and_restores_configuration(self):
        db = SimpleNamespace(vendor="postgresql", in_atomic_block=False,
                             close=Mock(), settings_dict={"CONN_MAX_AGE": 17, "OPTIONS": {}})
        output = io.StringIO()
        with patch.object(profiler, "connection", db), patch.object(
            profiler, "WSGIHandler", return_value=object()
        ), patch.object(profiler, "sample_document"), patch.object(
            profiler, "run_scenario", return_value={"routes": {}}
        ) as run:
            profiler.Command(stdout=output).handle(samples=3, configured_pool=False)
        self.assertEqual([call.kwargs["max_age"] for call in run.call_args_list], [0, 60])
        self.assertEqual(db.settings_dict["CONN_MAX_AGE"], 17)
        report = json.loads(output.getvalue())
        self.assertEqual(report["configured_conn_max_age_seconds"], 17)
        self.assertEqual(set(report["scenarios"]), {"close_each_request", "persistent_60_seconds"})

"""Offline tests for the local document profiler (no live network)."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from apps.core.public_performance import (
    CATALOG_DB_COUNTS, CATALOG_DB_TIMINGS, profile_catalog_db,
)
from scripts.profile_public_http import ROUTES, collect, parse_timing, sample

HEADER = ('upstream;dur=8, app;dur=70.00, db;dur=4.25, db-count;desc="4", '
          'authentication;dur=0.01, pricing;dur=40.00, page_render;dur=65.00, '
          'pricing_read;dur=39.00, pricing_format;dur=0.10')


class PublicHTTPProfilerTests(SimpleTestCase):
    def test_allowlisted_header_parsing_and_no_arbitrary_values(self):
        result = parse_timing(HEADER + ', unknown;desc="private-value"')
        self.assertEqual(result["db_queries"], 4)
        self.assertEqual(result["pricing_read_ms"], 39)
        self.assertEqual(result["app_ms"], 70)
        self.assertNotIn("upstream_ms", result)
        self.assertNotIn("private-value", str(result))

    def test_missing_or_duplicate_metrics_fail(self):
        for header in ("", "app;dur=1", HEADER + ", app;dur=2"):
            with self.subTest(header=header), self.assertRaises(ValueError):
                parse_timing(header)

    def test_missing_metrics_identify_route_without_echoing_headers(self):
        with self.assertRaisesRegex(ValueError, "/products/: Server-Timing header absent"):
            parse_timing(None, "/products/")
        with self.assertRaises(ValueError) as exc:
            parse_timing('app;dur=1, unknown;desc="private-value"', "/pricing/")
        message = str(exc.exception)
        self.assertIn("/pricing/: missing timing fields:", message)
        self.assertIn("pricing_read_ms", message)
        self.assertIn("recognized fields: app_ms", message)
        self.assertNotIn("private-value", message)

    def test_strict_db_detail_contract(self):
        with self.assertRaisesRegex(ValueError, "pricing_connect_ms"):
            parse_timing(HEADER, "/", require_db_detail=True)
        extra = ", ".join(
            [f"{key};dur=0.01" for key in CATALOG_DB_TIMINGS]
            + [f'{key};desc="4"' for key in CATALOG_DB_COUNTS]
        )
        metrics = parse_timing(HEADER + ", " + extra, "/", require_db_detail=True)
        self.assertEqual(metrics["pricing_connect_ms"], 0.01)
        self.assertEqual(metrics["pricing_sql_count"], 4)

    @patch("scripts.profile_public_http.http.client.HTTPConnection")
    def test_sample_profiles_real_document_contract_without_exposing_body(self, factory):
        conn = factory.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = lambda name, default=None: {
            "Server-Timing": HEADER, "Content-Type": "text/html; charset=utf-8",
        }.get(name, default)
        response.read.return_value = (
            b'<article data-pricing-plan="free"></article>'
            b'<article data-pricing-plan="pro"></article>'
            b'<article data-pricing-plan="studio"></article>'
            b'<article data-pricing-plan="enterprise"></article>private-value'
        )
        row = sample("/", 8000)
        factory.assert_called_once_with("127.0.0.1", 8000, timeout=30)
        conn.request.assert_called_once_with(
            "GET", "/", headers={"Connection": "close", "Accept-Encoding": "identity"},
        )
        conn.close.assert_called_once()
        self.assertEqual(row["status"], 200)
        self.assertEqual(row["render_excluding_pricing_ms"], 25)
        self.assertNotIn("private-value", str(row))
        self.assertIn("outside_app_ms", row)
        response.read.return_value = b"Pricing is temporarily unavailable"
        with self.assertRaisesRegex(ValueError, "catalog is incomplete"):
            sample("/pricing/", 8000)
        response.status = 302
        with self.assertRaisesRegex(ValueError, "received 302"):
            sample("/", 8000)
        self.assertEqual(conn.close.call_count, 3)

    @patch("scripts.profile_public_http.sample")
    def test_interleaved_samples_and_medians(self, measure):
        measure.side_effect = [
            {"status": 200, "app_ms": value, "db_queries": 4}
            for value in (10, 20, 30) for _ in ROUTES
        ]
        report = collect(8000, 3)
        self.assertEqual([call.args for call in measure.call_args_list],
                         [(route, 8000) for _ in range(3) for route in ROUTES])
        self.assertEqual(report["samples_per_route"], 3)
        for result in report["routes"].values():
            self.assertEqual(result["median"], {"app_ms": 20, "db_queries": 4})
            self.assertEqual(len(result["samples"]), 3)


@override_settings(DEBUG=True, PUBLIC_PERFORMANCE_TIMING=True,
                   PUBLIC_PERFORMANCE_LOGGING=True, PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=True)
class PublicHTTPMiddlewareIntegrationTests(TestCase):
    def test_all_four_actual_routes_emit_parseable_phase_headers(self):
        # Use the actual middleware chain and rendered routes, not mock headers.
        for path in ROUTES:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                metrics = parse_timing(response.get("Server-Timing"), path, require_db_detail=True)
                self.assertGreaterEqual(metrics["app_ms"], 0)
                self.assertEqual(metrics["db_queries"], 4 if path in ("/", "/pricing/") else 0)
                if path in ("/", "/pricing/"):
                    self.assertEqual(metrics["pricing_sql_count"], 4)
                    self.assertEqual(metrics["pricing_cursor_count"], 4)
                    # Django TestCase already holds a connection.
                    self.assertEqual(metrics["pricing_connect_count"], 0)
                    self.assertEqual(metrics["pricing_q_other_ms"], 0)
                    self.assertAlmostEqual(
                        metrics["pricing_sql_ms"],
                        sum(metrics[f"pricing_q{i}_ms"] for i in range(1, 5)), delta=0.05,
                    )
                    self.assertLessEqual(
                        sum(metrics[key + "_ms"] for key in (
                            "pricing_connect", "pricing_health", "pricing_cursor",
                            "pricing_sql", "pricing_read_other",
                        )), metrics["pricing_read_ms"] + 0.05,
                    )
                else:
                    self.assertNotIn("pricing_connect_ms", metrics)


class CatalogDBSpanTests(SimpleTestCase):
    class FakeDB:
        def __init__(self):
            self.wrapper = None

        def connect(self):
            return None

        def close_if_health_check_failed(self):
            return None

        def cursor(self):
            self.close_if_health_check_failed()
            self.connect()

        @contextmanager
        def execute_wrapper(self, wrapper):
            self.wrapper = wrapper
            try:
                yield
            finally:
                self.wrapper = None

    @override_settings(DEBUG=True)
    def test_scoped_methods_restore_on_exception_and_do_not_open_connection(self):
        db = self.FakeDB()
        original = db.cursor
        db.cursor = original  # preserve pre-existing instance override
        stats = {"catalog_db_enabled": True}
        request = SimpleNamespace(_public_db_diagnostics=stats)
        with patch("apps.core.public_performance.connections", {"default": db}):
            with self.assertRaisesRegex(RuntimeError, "synthetic"):
                with profile_catalog_db(request):
                    self.assertIsNotNone(db.wrapper)
                    db.cursor()
                    db.wrapper(lambda *args: None, "private SQL", ("private value",), False, {})
                    raise RuntimeError("synthetic")
        self.assertIs(db.cursor, original)
        self.assertNotIn("connect", db.__dict__)
        self.assertNotIn("close_if_health_check_failed", db.__dict__)
        self.assertIsNone(db.wrapper)
        metrics = stats["catalog_db"]
        self.assertEqual(metrics["pricing_connect_count"], 1)
        self.assertEqual(metrics["pricing_cursor_count"], 1)
        self.assertEqual(metrics["pricing_health_count"], 1)
        self.assertEqual(metrics["pricing_sql_count"], 1)
        self.assertEqual(metrics["pricing_q1"], metrics["pricing_sql"])
        self.assertNotIn("private", str(metrics))

    @override_settings(DEBUG=False)
    def test_disabled_and_production_paths_do_not_touch_database_wrapper(self):
        with patch("apps.core.public_performance.connections") as connections:
            with profile_catalog_db(SimpleNamespace(_public_db_diagnostics={"catalog_db_enabled": True})):
                pass
            connections.__getitem__.assert_not_called()
        with override_settings(DEBUG=True):
            with patch("apps.core.public_performance.connections") as connections:
                with profile_catalog_db(None):
                    pass
                connections.__getitem__.assert_not_called()

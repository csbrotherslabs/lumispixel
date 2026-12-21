import json
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import ProgrammingError
from django.test import SimpleTestCase, TestCase, override_settings

from apps.core.management.commands.profile_public_catalog import sample_catalog


class PublicCatalogProfilerTests(SimpleTestCase):
    @override_settings(DEBUG=True)
    def test_command_reports_paired_samples_and_medians_without_details(self):
        prefix = "apps.core.management.commands.profile_public_catalog."
        def sample(*, cold):
            return {
                "connection_ms": 120 if cold else 0,
                "catalog_ms": 80, "total_ms": 200 if cold else 80,
                "query_ms": 60, "query_count": 4,
                "query_ms_by_order": [10, 20, 15, 15],
                "pricing_read_ms": 75, "pricing_format_ms": 2,
                "plan_count": 4,
            }
        output = StringIO()
        with patch(prefix + "connection") as db, patch(prefix + "sample_catalog", side_effect=sample) as probe:
            db.in_atomic_block = False
            db.vendor = "postgresql"
            call_command("profile_public_catalog", "--samples", "3", stdout=output)
        report = json.loads(output.getvalue())
        self.assertEqual([call.kwargs["cold"] for call in probe.call_args_list], [True, False] * 3)
        self.assertEqual(report["median"]["cold"]["total_ms"], 200)
        self.assertEqual(report["median"]["warm"]["total_ms"], 80)
        self.assertEqual(len(report["samples"]["cold"]), 3)
        self.assertEqual(report["query_order"], ["plans", "prices", "allowances", "entitlements"])
        db.close.assert_called_once_with()
        self.assertNotIn("DATABASE_URL", output.getvalue())
        self.assertNotIn("SELECT", output.getvalue())

    @override_settings(DEBUG=False)
    def test_command_rejects_production(self):
        with self.assertRaisesMessage(CommandError, "local DEBUG"):
            call_command("profile_public_catalog", stdout=StringIO())

    @override_settings(DEBUG=True)
    def test_command_rejects_invalid_sample_count(self):
        with self.assertRaisesMessage(CommandError, "between 3 and 20"):
            call_command("profile_public_catalog", "--samples", "2", stdout=StringIO())


    def test_connection_failure_reports_stage_and_sanitized_sqlstate(self):
        prefix = "apps.core.management.commands.profile_public_catalog."
        driver_error = RuntimeError("private connection details")
        driver_error.sqlstate = "42703"
        error = ProgrammingError("private query")
        error.__cause__ = driver_error
        with patch(prefix + "connection") as db:
            db.vendor = "postgresql"
            db.ensure_connection.side_effect = error
            with self.assertRaises(CommandError) as caught:
                sample_catalog(cold=True)
        message = str(caught.exception)
        self.assertIn("state=cold; stage=connection_open; SQLSTATE=42703", message)
        self.assertNotIn("private", message)

    def test_catalog_query_failure_identifies_query_order(self):
        from contextlib import contextmanager

        prefix = "apps.core.management.commands.profile_public_catalog."
        driver_error = RuntimeError("private database details")
        driver_error.pgcode = "42P01"
        error = ProgrammingError("private SQL")
        error.__cause__ = driver_error
        wrappers = []

        @contextmanager
        def install(wrapper):
            wrappers.append(wrapper)
            yield

        def catalog(**kwargs):
            def fail(*args):
                raise error
            wrappers[0](lambda *args: None, "secret", [], False, {})
            wrappers[0](fail, "secret", [], False, {})

        with patch(prefix + "connection") as db, patch(prefix + "pricing_catalog", side_effect=catalog):
            db.vendor = "postgresql"
            db.execute_wrapper.side_effect = install
            with self.assertRaises(CommandError) as caught:
                sample_catalog(cold=False)
        message = str(caught.exception)
        self.assertIn("state=warm; stage=prices; SQLSTATE=42P01", message)
        self.assertNotIn("private", message)
        self.assertNotIn("secret", message)

    def test_invalid_sqlstate_is_not_disclosed(self):
        from apps.core.management.commands.profile_public_catalog import catalog_error

        error = ProgrammingError("private SQL")
        error.__cause__ = RuntimeError("private database details")
        error.__cause__.sqlstate = "private"
        with patch("apps.core.management.commands.profile_public_catalog.connection") as db:
            db.vendor = "postgresql"
            message = str(catalog_error(error, "catalog_outside_execute", cold=True))
        self.assertIn("SQLSTATE=unavailable", message)
        self.assertNotIn("private", message)


class PublicCatalogProfilerIntegrationTests(TestCase):
    def test_warm_sample_uses_real_catalog_without_returning_prices(self):
        with self.assertNumQueries(4):
            sample = sample_catalog(cold=False)
        self.assertEqual(sample["query_count"], 4)
        self.assertEqual(len(sample["query_ms_by_order"]), 4)
        self.assertGreater(sample["plan_count"], 0)
        self.assertGreaterEqual(sample["connection_ms"], 0)
        self.assertGreaterEqual(sample["catalog_ms"], sample["query_ms"])
        self.assertNotIn("catalog", sample)
        self.assertNotIn("sql", sample)

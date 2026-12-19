"""Database-backed verification of the isolated diagnostic middleware boundary."""
import os
from unittest.mock import patch

from django.conf import settings
from django.db import connection
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings

from .iw17_attribution import HEADER, IsolatedTimingMiddleware, decode_timing


class IsolatedAttributionTests(TestCase):
    def test_real_request_instrumentation_counts_query_and_preserves_body(self):
        def view(request):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                self.assertEqual(cursor.fetchone(), (1,))
            response = HttpResponse("synthetic", status=403)
            response["Cache-Control"] = "no-store"
            return response

        request = RequestFactory().get("/synthetic/", REMOTE_ADDR="127.0.0.1")
        with patch.dict(os.environ, {"IW17_CAPACITY_PROFILE": "attribution"}):
            result = IsolatedTimingMiddleware(view)(request)
        self.assertEqual(result.status_code, 403)
        self.assertEqual(result.content, b"synthetic")
        self.assertEqual(result["Cache-Control"], "no-store")
        measured = decode_timing(result[HEADER])
        self.assertGreaterEqual(measured["queries"], 1)
        self.assertGreaterEqual(measured["application_us"], 0)

    def test_default_mode_never_adds_diagnostic_header(self):
        request = RequestFactory().get("/synthetic/")
        with patch.dict(os.environ, {"IW17_CAPACITY_PROFILE": "smoke"}):
            response = IsolatedTimingMiddleware(lambda _: HttpResponse("ok"))(request)
        self.assertNotIn(HEADER, response)
        self.assertNotIn("apps.internal_ops.iw17_attribution.IsolatedTimingMiddleware",
                         settings.MIDDLEWARE)

    @override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False)
    def test_refuses_nonisolated_settings_before_view(self):
        request = RequestFactory().get("/synthetic/", REMOTE_ADDR="127.0.0.1")
        with patch.dict(os.environ, {"IW17_CAPACITY_PROFILE": "attribution"}):
            with self.assertRaises(RuntimeError):
                IsolatedTimingMiddleware(lambda _: self.fail("Unexpected view"))(request)

"""Stdlib regressions for the configured logging filter and request correlation."""
import logging
import sys
import unittest
from types import SimpleNamespace

from apps.core.observability import RequestIDMiddleware, SensitiveDataFilter, redact


class LogSafetyTests(unittest.TestCase):
    def test_multiword_headers_and_cookie_values_are_redacted(self):
        for message, secret in (
            ("Authorization: Bearer synthetic-bearer", "synthetic-bearer"),
            ("Proxy-Authorization=Basic synthetic-basic", "synthetic-basic"),
            ("Cookie: sessionid=synthetic-session; csrftoken=synthetic-csrf", "synthetic-csrf"),
            ("'Authorization': 'Bearer synthetic-header'", "synthetic-header"),
            ('password="synthetic multiword" harmless=value', "synthetic multiword"),
        ):
            with self.subTest(message=message):
                self.assertNotIn(secret, redact(message))
        self.assertNotIn("synthetic-session", redact("Cookie: sessionid=synthetic-session; other=synthetic-other"))
        self.assertIn("harmless=value", redact('password="synthetic multiword" harmless=value'))

    def test_exception_stack_and_message_have_redacted_standard_rendering(self):
        try:
            raise RuntimeError("token=synthetic-exception")
        except RuntimeError:
            record = logging.LogRecord("test", logging.ERROR, __file__, 1,
                "Authorization: Bearer %s", ("synthetic-message",), sys.exc_info())
        record.stack_info = "Stack: password=synthetic-stack"
        SensitiveDataFilter().filter(record)
        rendered = logging.Formatter("%(request_id)s %(message)s").format(record)
        for secret in ("synthetic-exception", "synthetic-message", "synthetic-stack"):
            self.assertNotIn(secret, rendered)
        self.assertIn("RuntimeError", rendered)
        self.assertIn("[REDACTED]", rendered)

    def test_request_correlation_preserves_valid_id_and_resets_context(self):
        def handler(request):
            record = logging.LogRecord("test", logging.INFO, __file__, 1, "ok", (), None)
            SensitiveDataFilter().filter(record)
            self.assertEqual(record.request_id, request.request_id)
            return {}
        request = SimpleNamespace(META={"HTTP_X_REQUEST_ID": "deploy-check-123"})
        self.assertEqual(RequestIDMiddleware(handler)(request)["X-Request-ID"], "deploy-check-123")
        record = logging.LogRecord("test", logging.INFO, __file__, 1, "ok", (), None)
        SensitiveDataFilter().filter(record)
        self.assertEqual(record.request_id, "-")

    def test_unsafe_request_id_and_explicit_log_id_not_reused(self):
        request = SimpleNamespace(META={"HTTP_X_REQUEST_ID": "malicious\nrequest id"})
        response = RequestIDMiddleware(lambda _: {})(request)
        self.assertRegex(response["X-Request-ID"], r"^[0-9a-f]{32}$")
        record = logging.LogRecord("test", logging.INFO, __file__, 1, "ok", (), None)
        record.request_id = "fake\nline"
        SensitiveDataFilter().filter(record)
        self.assertEqual(record.request_id, "-")
        def fail(_):
            raise RuntimeError("synthetic")
        with self.assertRaises(RuntimeError):
            RequestIDMiddleware(fail)(SimpleNamespace(META={"HTTP_X_REQUEST_ID": "valid"}))
        record = logging.LogRecord("test", logging.INFO, __file__, 1, "ok", (), None)
        SensitiveDataFilter().filter(record)
        self.assertEqual(record.request_id, "-")

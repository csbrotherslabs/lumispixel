"""Focused validation contracts for the isolated static delivery command."""
import gzip
import io
from pathlib import Path

from django.conf import settings
from unittest.mock import Mock, patch

import brotli
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from apps.core.management.commands import validate_public_static_delivery as validator


class PublicStaticDeliveryTests(SimpleTestCase):
    payload = b".example { color: red; margin: 0; }\n" * 500

    def asset_response(self, handler, path, encoding, **kwargs):
        body = {"identity": lambda b: b, "gzip": gzip.compress,
                "br": brotli.compress}[encoding](self.payload)
        headers = {
            "content-type": "text/css",
            "content-length": str(len(body)),
            "cache-control": "max-age=315360000, public, immutable",
            "vary": "Accept-Encoding",
        }
        if encoding != "identity":
            headers["content-encoding"] = encoding
        return 200, headers, body

    def test_asset_verifies_real_decoded_bytes_and_negotiation(self):
        with patch.object(validator, "probe", side_effect=self.asset_response) as probe:
            result = validator.verify_asset(None, "/static/probe.123456abcdef.css",
                                            self.payload, compressed=True)
        self.assertEqual(probe.call_count, 3)
        self.assertEqual(result["identity"]["body_bytes"], len(self.payload))
        self.assertLess(result["br"]["body_bytes"], len(self.payload))
        self.assertLess(result["gzip"]["body_bytes"], len(self.payload))
        self.assertTrue(all(row["decoded_matches"] for row in result.values()))

    def test_asset_rejects_wrong_bytes_encoding_cache_and_vary(self):
        for failure in ("bytes", "encoding", "cache", "vary"):
            def corrupt(handler, path, encoding, **kwargs):
                status, headers, body = self.asset_response(handler, path, encoding)
                if failure == "bytes":
                    body = body + b"x" if encoding == "identity" else body
                    headers["content-length"] = str(len(body))
                if failure == "encoding" and encoding == "gzip":
                    headers.pop("content-encoding")
                if failure == "cache":
                    headers["cache-control"] = "public, max-age=300"
                if failure == "vary":
                    headers.pop("vary")
                return status, headers, body

            with self.subTest(failure=failure), patch.object(validator, "probe", side_effect=corrupt):
                with self.assertRaises(CommandError):
                    validator.verify_asset(None, "/static/probe.123456abcdef.css",
                                           self.payload, compressed=True)

    def test_document_checks_manifest_and_dynamic_boundary(self):
        storage = Mock()
        storage.url.side_effect = lambda name: "/static/" + name + ".hash"
        body = b" ".join(storage.url("css/" + name).encode()
                         for name in validator.ROUTE_CSS["/pricing/"])
        body += b"".join(b'<article data-pricing-plan="' + code + b'"></article>'
                         for code in (b"free", b"pro", b"studio", b"enterprise"))
        headers = {"content-type": "text/html", "cloudflare-cdn-cache-control": "no-store"}
        with patch.object(validator, "probe", return_value=(200, headers, body)):
            report = validator.verify_document(None, "/pricing/", storage)
            self.assertTrue(report["edge_no_store"])
            self.assertTrue(report["manifest_css_present"])
            self.assertEqual(report["identity_bytes"], len(body))
            self.assertNotIn("body", report)
            with self.assertRaisesRegex(CommandError, "private/no-store"):
                validator.verify_document(None, "/pricing/", storage, session_cookie=True)
        with patch.object(validator, "probe", return_value=(200, {}, body)):
            with self.assertRaises(CommandError):
                validator.verify_document(None, "/pricing/", storage)
        with patch.object(validator, "probe", return_value=(200, headers, b"missing")):
            with self.assertRaisesRegex(CommandError, "manifest URL"):
                validator.verify_document(None, "/pricing/", storage)

    @override_settings(DEBUG=False)
    def test_rejects_production_before_collectstatic(self):
        with patch.object(validator, "call_command") as call:
            with self.assertRaisesRegex(CommandError, "development config.settings"):
                validator.Command().handle()
        call.assert_not_called()

    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings_test")
    def test_rejects_test_settings_before_collectstatic(self):
        with patch.object(validator, "call_command") as call:
            with self.assertRaisesRegex(CommandError, "development config.settings"):
                validator.Command().handle()
        call.assert_not_called()


    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings")
    def test_candidate_server_is_loopback_only_and_uses_collected_assets(self):
        calls = []
        roots = []

        def call(name, *args, **kwargs):
            calls.append((name, args, kwargs))
            if name == "runserver":
                self.assertFalse(settings.DEBUG)
                self.assertFalse(settings.WHITENOISE_USE_FINDERS)
                self.assertFalse(settings.WHITENOISE_AUTOREFRESH)
                self.assertEqual(settings.STORAGES["staticfiles"]["BACKEND"], validator.BACKEND)
                self.assertTrue(Path(settings.STATIC_ROOT).is_dir())
                roots.append(Path(settings.STATIC_ROOT))

        with patch.object(validator, "stale_bundles", return_value=[]), patch.object(
            validator, "call_command", side_effect=call
        ), patch.object(validator, "collect_report", return_value={"schema_version": 1}), patch.object(
            validator.connections, "close_all"
        ):
            validator.Command(stdout=io.StringIO()).handle(serve=True, port=8765)
        self.assertEqual([entry[0] for entry in calls],
                         ["build_public_responsive_assets", "collectstatic", "runserver"])
        self.assertEqual(calls[-1][1], ("127.0.0.1:8765",))
        self.assertEqual(calls[-1][2], {"use_reloader": False, "use_static_handler": False})
        self.assertFalse(roots[0].exists())
        self.assertTrue(settings.DEBUG)

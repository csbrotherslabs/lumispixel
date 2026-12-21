import gzip
import json
import brotli
import tempfile
from pathlib import Path

from django.contrib.staticfiles.storage import storages
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.http import HttpResponse
from django.urls import resolve
from whitenoise.middleware import WhiteNoiseMiddleware

from apps.core.static_cache_policy import DynamicCacheBoundaryMiddleware


MANIFEST_BACKEND = "whitenoise.storage.CompressedManifestStaticFilesStorage"


def manifest_storages():
    return {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": MANIFEST_BACKEND},
    }


class StaticDeploymentTests(SimpleTestCase):
    @override_settings(STORAGES=manifest_storages())
    def test_production_static_backend_is_manifest_whitenoise(self):
        self.assertEqual(
            storages["staticfiles"].__class__.__module__
            + "."
            + storages["staticfiles"].__class__.__name__,
            MANIFEST_BACKEND,
        )

    @override_settings(STORAGES=manifest_storages())
    def test_collectstatic_builds_manifest_with_hashed_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with override_settings(STATIC_ROOT=root):
                call_command("collectstatic", interactive=False, clear=True, verbosity=0)
                manifest_path = root / "staticfiles.json"
                self.assertTrue(manifest_path.exists())
                manifest = json.loads(manifest_path.read_text())
                self.assertTrue(manifest["paths"])
                source, hashed = next(
                    (source, hashed)
                    for source, hashed in manifest["paths"].items()
                    if source != hashed
                )
                self.assertNotEqual(source, hashed)
                self.assertTrue((root / hashed).exists())

    @override_settings(STORAGES=manifest_storages())
    def test_manifest_storage_rejects_missing_asset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with override_settings(STATIC_ROOT=root):
                call_command("collectstatic", interactive=False, clear=True, verbosity=0)
                with self.assertRaises(ValueError):
                    storages["staticfiles"].url(
                        "definitely-missing-lumispixel-asset.css"
                    )

    @override_settings(
        STORAGES=manifest_storages(),
        DEBUG=False,
        WHITENOISE_MAX_AGE=300,
        WHITENOISE_AUTOREFRESH=False,
        WHITENOISE_USE_FINDERS=False,
        STATICFILES_FINDERS=["django.contrib.staticfiles.finders.FileSystemFinder"],
    )
    def test_static_response_cache_and_compression_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source"
            source.mkdir()
            root = Path(directory) / "collected"
            payload = b".example { color: red; margin: 0; }\n" * 1000
            (source / "probe.css").write_bytes(payload)
            with override_settings(STATIC_ROOT=root, STATICFILES_DIRS=[source]):
                call_command("collectstatic", interactive=False, verbosity=0)
                hashed_url = storages["staticfiles"].url("probe.css")
                self.assertNotEqual(hashed_url, "/static/probe.css")
                origin = DynamicCacheBoundaryMiddleware(lambda request: HttpResponse("dynamic"))
                middleware = WhiteNoiseMiddleware(origin)
                factory = RequestFactory()
                for encoding, decompress in (
                    ("br", brotli.decompress),
                    ("gzip", gzip.decompress),
                    ("identity", lambda data: data),
                ):
                    with self.subTest(encoding=encoding):
                        response = middleware(factory.get(hashed_url, HTTP_ACCEPT_ENCODING=encoding))
                        try:
                            self.assertEqual(response.status_code, 200)
                            self.assertIn("immutable", response["Cache-Control"])
                            self.assertIn("public", response["Cache-Control"])
                            self.assertIn("Accept-Encoding", response["Vary"])
                            self.assertEqual(response.get("Content-Encoding", "identity"), encoding)
                            self.assertNotIn("Cloudflare-CDN-Cache-Control", response)
                            self.assertEqual(decompress(b"".join(response.streaming_content)), payload)
                        finally:
                            response.close()
                plain = middleware(factory.get("/static/probe.css"))
                try:
                    self.assertIn("max-age=300", plain["Cache-Control"])
                    self.assertNotIn("immutable", plain["Cache-Control"])
                finally:
                    plain.close()
                dynamic = middleware(factory.get("/products/"))
                self.assertEqual(dynamic["Cloudflare-CDN-Cache-Control"], "no-store")

    def test_account_and_session_html_are_never_cached(self):
        from django.conf import settings

        factory = RequestFactory()
        middleware = DynamicCacheBoundaryMiddleware(lambda request: HttpResponse("dynamic"))
        account = factory.get("/accounts/login/")
        account.resolver_match = resolve(account.path_info)
        personalized = factory.get("/products/")
        personalized.COOKIES[settings.SESSION_COOKIE_NAME] = "test-session"
        for request in (account, personalized):
            with self.subTest(path=request.path):
                response = middleware(request)
                self.assertIn("private", response["Cache-Control"])
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(response["Cloudflare-CDN-Cache-Control"], "no-store")
        anonymous = middleware(factory.get("/products/"))
        self.assertNotIn("Cache-Control", anonymous)
        self.assertEqual(anonymous["Cloudflare-CDN-Cache-Control"], "no-store")

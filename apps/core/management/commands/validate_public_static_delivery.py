"""Validate a disposable WhiteNoise candidate; never touch deployed static files."""
import gzip
import io
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from wsgiref.util import setup_testing_defaults

import brotli
from django.conf import settings
from django.contrib.staticfiles.storage import storages
from django.core.handlers.wsgi import WSGIHandler
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.test.utils import override_settings

from apps.core.public_responsive_assets import FAVICON_SOURCE, MANIFEST
from scripts.build_public_css import BUNDLES, stale_bundles

BACKEND = "whitenoise.storage.CompressedManifestStaticFilesStorage"
TTL = 300
CSS = tuple("css/" + name for name in BUNDLES)
JS = ("js/public_lean_shell.js", "js/public_premium_navigation.js")
FONTS = (
    "fonts/public/playfair-display-latin-wght-normal.woff2",
    "fonts/public/playfair-display-latin-wght-italic.woff2",
    "fonts/public/sora-latin-wght-normal.woff2",
)
ROUTE_CSS = {
    "/": ("public_core.bundle.css", "public_catalog_shell.bundle.css",
          "public_home_mobile.bundle.css", "public_home_desktop.bundle.css"),
    "/products/": ("public_core.bundle.css", "public_products.bundle.css", "public_shell.bundle.css"),
    "/pricing/": ("public_core.bundle.css", "public_pricing.bundle.css"),
    "/get-started/": ("public_core.bundle.css", "public_get_started.bundle.css"),
}
ENCODINGS = ("identity", "gzip", "br")


def require(condition, label):
    if not condition:
        raise CommandError(label)


def probe(handler, path, encoding="identity", *, session_cookie=False):
    """Use the actual WSGI response, including WhiteNoise's streamed bytes."""
    environ = {}
    setup_testing_defaults(environ)
    environ.update({
        "REQUEST_METHOD": "GET", "PATH_INFO": unquote(path), "QUERY_STRING": "",
        "SERVER_NAME": "127.0.0.1", "SERVER_PORT": "443",
        "HTTP_HOST": "127.0.0.1", "wsgi.url_scheme": "https",
        "HTTP_ACCEPT_ENCODING": encoding, "wsgi.input": io.BytesIO(),
    })
    if session_cookie:
        # Deliberately invalid, not a real credential or authenticated session.
        environ["HTTP_COOKIE"] = f"{settings.SESSION_COOKIE_NAME}=x"
    meta = {}

    def start_response(status, headers, exc_info=None):
        meta["status"] = int(status.split()[0])
        meta["headers"] = {name.lower(): value for name, value in headers}

    response = handler(environ, start_response)
    try:
        body = b"".join(response)
    finally:
        response.close()
    return meta["status"], meta["headers"], body


def tokens(value):
    return {item.strip().lower() for item in value.split(",")}


def verify_asset(handler, url, payload, *, compressed, immutable=True):
    result = {}
    for encoding in ENCODINGS:
        status, headers, body = probe(handler, url, encoding)
        require(status == 200, f"{url}: expected HTTP 200 ({encoding}).")
        actual = headers.get("content-encoding", "identity").lower()
        expected = encoding if compressed else "identity"
        require(actual == expected, f"{url}: unexpected content encoding ({encoding}).")
        cache = tokens(headers.get("cache-control", ""))
        require("public" in cache, f"{url}: missing public cache directive.")
        if immutable:
            require("immutable" in cache, f"{url}: missing immutable cache directive.")
            ages = [int(item[8:]) for item in cache
                    if re.fullmatch(r"max-age=[0-9]+", item)]
            require(len(ages) == 1 and ages[0] >= 31536000,
                    f"{url}: hashed asset must have at least a one-year max-age.")
        else:
            require("immutable" not in cache and f"max-age={TTL}" in cache,
                    f"{url}: incorrect unversioned cache lifetime.")
        require("no-store" not in cache and "private" not in cache,
                f"{url}: contradictory static cache directives.")
        require("cloudflare-cdn-cache-control" not in headers,
                f"{url}: dynamic cache boundary unexpectedly applied to static.")
        if compressed:
            require("accept-encoding" in tokens(headers.get("vary", "")),
                    f"{url}: missing Vary: Accept-Encoding.")
        decoded = {"gzip": gzip.decompress, "br": brotli.decompress,
                   "identity": lambda data: data}[actual](body)
        require(decoded == payload, f"{url}: decoded bytes differ from collected asset.")
        require(headers.get("content-length") == str(len(body)),
                f"{url}: incorrect Content-Length.")
        if actual != "identity":
            require(len(body) < len(payload), f"{url}: compression is not smaller.")
        mime = headers.get("content-type", "").split(";")[0].strip().lower()
        valid_mime = {
            ".css": {"text/css"}, ".js": {"application/javascript", "text/javascript",
                                        "application/x-javascript"},
            ".woff2": {"font/woff2", "application/font-woff2", "application/octet-stream"},
            ".png": {"image/png"}, ".webp": {"image/webp"},
        }
        require(mime in valid_mime[Path(url).suffix], f"{url}: unexpected MIME type.")
        result[encoding] = {
            "status": status, "content_encoding": actual, "body_bytes": len(body),
            "content_type": mime, "cache_control": headers["cache-control"],
            "vary_accept_encoding": "accept-encoding" in tokens(headers.get("vary", "")),
            "decoded_matches": True,
        }
    return result


def verify_document(handler, path, storage, *, session_cookie=False):
    status, headers, body = probe(handler, path, session_cookie=session_cookie)
    require(status == 200, f"{path}: expected HTTP 200 document.")
    require(headers.get("content-type", "").split(";")[0].strip().lower() == "text/html",
            f"{path}: expected HTML.")
    require(headers.get("cloudflare-cdn-cache-control") == "no-store",
            f"{path}: missing dynamic edge no-store boundary.")
    require(headers.get("content-encoding", "identity") == "identity",
            f"{path}: expected an identity document.")
    if session_cookie or path == "/get-started/":
        cache = tokens(headers.get("cache-control", ""))
        require({"private", "no-store"} <= cache, f"{path}: missing private/no-store.")
    for css in ROUTE_CSS[path]:
        url = storage.url("css/" + css)
        require(url.encode() in body, f"{path}: missing manifest URL for {css}.")
    if path in ("/", "/pricing/"):
        codes = set(re.findall(rb'data-pricing-plan="([a-z0-9_-]+)"', body))
        require({b"free", b"pro", b"studio", b"enterprise"} <= codes,
                f"{path}: launch catalog incomplete; check development database.")
    # Estimates only: Nginx/Cloudflare may negotiate different settings.
    return {
        "status": status, "identity_bytes": len(body),
        "estimated_gzip_level6_bytes": len(gzip.compress(body, compresslevel=6, mtime=0)),
        "estimated_brotli_quality5_bytes": len(brotli.compress(body, quality=5)),
        "edge_no_store": True, "manifest_css_present": True,
        "private_no_store": {"private", "no-store"} <= tokens(headers.get("cache-control", "")),
    }


def collect_report(root):
    storage = storages["staticfiles"]
    handler = WSGIHandler()
    assets = {}
    manifest = json.loads((root / "staticfiles.json").read_text(encoding="utf-8"))["paths"]
    responsive = json.loads((Path(settings.BASE_DIR) / "static" / MANIFEST).read_text(encoding="utf-8"))
    variants = [item["path"] for entry in responsive["assets"].values()
                for item in entry["variants"]]
    for variant in variants:
        require(variant in manifest and (root / manifest[variant]).is_file(),
                "A generated responsive asset is missing from the collected manifest.")
    # Probe the actual favicon and canyon candidates if the registry produced them.
    probes = [item["path"] for item in responsive["assets"][FAVICON_SOURCE]["variants"]]
    canyon = responsive["assets"]["img/landing/gallery/destination-canyon-sunset.webp"]["variants"]
    if canyon:
        probes.append(min(canyon, key=lambda item: abs(item["width"] - 744))["path"])
    for name in CSS + JS + FONTS + tuple(probes):
        url = storage.url(name)
        hashed = manifest[name]
        require(hashed != name and urlsplit(url).path == "/static/" + hashed,
                f"{name}: expected a fingerprinted local URL.")
        payload = (root / hashed).read_bytes()
        compressed = name in CSS or name in JS
        assets[name] = {"hashed_url": url, "responses": verify_asset(
            handler, url, payload, compressed=compressed,
        )}
    plain = "css/public_core.bundle.css"
    unhashed = verify_asset(handler, "/static/" + plain, (root / plain).read_bytes(),
                            compressed=True, immutable=False)
    documents = {path: verify_document(handler, path, storage) for path in ROUTE_CSS}
    session = verify_document(handler, "/products/", storage, session_cookie=True)
    status, headers, _ = probe(handler, "/static/__missing_public_delivery_probe__.css")
    require(status == 404 and headers.get("cloudflare-cdn-cache-control") == "no-store",
            "Missing static file did not reach the dynamic no-store boundary.")
    return {
        "schema_version": 1, "profile": "isolated_collected_whitenoise_wsgi",
        "static_backend": BACKEND, "unversioned_max_age_seconds": TTL,
        "manifest_entries": len(manifest), "responsive_variants_verified": len(variants),
        "assets": assets, "unversioned_core": unhashed, "documents": documents,
        "session_cookie_boundary": session, "missing_static_status": status,
        "nginx_cloudflare_verified": False, "html_compression_measured_on_wire": False,
    }


class Command(BaseCommand):
    help = "Validate production-style static collection and local WSGI delivery; no deployment."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--serve", action="store_true",
                            help="After validation, serve the disposable candidate on loopback only.")
        parser.add_argument("--port", type=int, default=8765)

    def handle(self, *args, **options):
        if settings.SETTINGS_MODULE != "config.settings" or not settings.DEBUG:
            raise CommandError("Use development config.settings explicitly; do not run in test or production settings.")
        if not 1024 <= options.get("port", 8765) <= 65535:
            raise CommandError("Use a loopback port between 1024 and 65535.")
        if stale_bundles():
            raise CommandError("Public CSS bundles are stale; run scripts/build_public_css.py --check.")
        try:
            call_command("build_public_responsive_assets", check=True, stdout=io.StringIO())
            with tempfile.TemporaryDirectory(prefix="lumispixel-static-candidate-") as directory:
                root = Path(directory)
                storage_config = {**settings.STORAGES, "staticfiles": {"BACKEND": BACKEND}}
                with override_settings(
                    DEBUG=False, ALLOWED_HOSTS=["127.0.0.1"],
                    STATIC_ROOT=root, STATIC_URL="/static/", STORAGES=storage_config,
                    WHITENOISE_AUTOREFRESH=False, WHITENOISE_USE_FINDERS=False,
                    WHITENOISE_MAX_AGE=TTL, WHITENOISE_KEEP_ONLY_HASHED_FILES=False,
                    PUBLIC_PERFORMANCE_TIMING=False, PUBLIC_PERFORMANCE_LOGGING=False,
                    PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=False, PUBLIC_PERFORMANCE_BROWSER_DEBUG=False,
                ):
                    call_command("collectstatic", interactive=False, verbosity=0,
                                 stdout=io.StringIO())
                    try:
                        report = collect_report(root)
                        if options.get("serve"):
                            # Keep the isolated collection alive for browser audits.
                            # Explicitly disable runserver's staticfiles wrapper so
                            # requests exercise the same WhiteNoise middleware.
                            port = options.get("port", 8765)
                            self.stdout.write(json.dumps(report, indent=2))
                            self.stdout.write(
                                f"Local candidate: http://127.0.0.1:{port}/ "
                                "(Ctrl+C to stop; not a production server)."
                            )
                            call_command("runserver", f"127.0.0.1:{port}",
                                         use_reloader=False, use_static_handler=False)
                            return
                    finally:
                        connections.close_all()
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError(f"Static delivery validation failed: {type(exc).__name__}.") from None
        self.stdout.write(json.dumps(report, indent=2))

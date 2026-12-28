"""Opt-in, read-only SS1 card gateway. Never forward requests to the project WSGI app."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import os
import re
from uuid import UUID

from django.conf import settings
from django.db import close_old_connections, connection, transaction
from django.http import HttpRequest
from django.template.loader import render_to_string
from django.utils.html import format_html

LOCAL = "127.0.0.1:8791"
HEALTH = "/_ss1/health"


@dataclass(frozen=True)
class Selection:
    gallery: UUID
    version: UUID

    @property
    def path(self):
        return f"/galleries/g/{self.gallery}/"

    @property
    def short_path(self):
        from .links import gallery_code

        return "/g/" + gallery_code(self.gallery)

    @property
    def cover(self):
        return f"{self.path}social/{self.version}.jpg"


SITE_BUCKET = "lumispixel-dev-site-media"
SITE_TITLE = "SS1 Sunset Test"


def profile_problems(profile):
    """Return failed criteria only. Never emit database names, bucket names or keys."""
    db = profile.DATABASES["default"]
    bucket = profile.B2_BUCKET_NAME.strip().lower()
    checks = {
        "development source profile (DJANGO_DEBUG)": profile.DEBUG is True,
        "PostgreSQL engine": db["ENGINE"] == "django.db.backends.postgresql",
        "development pool name": db["NAME"] == "lumispixel-dev-pool",
        "DigitalOcean database host": db["HOST"].lower().endswith(".db.ondigitalocean.com"),
        "development pool port": str(db["PORT"]) == "25061",
        "GALLERY_STORAGE_ENVIRONMENT=dev": profile.GALLERY_STORAGE_ENVIRONMENT == "dev",
        "GALLERY_STORAGE_BACKEND=b2": profile.GALLERY_STORAGE_BACKEND == "b2",
        "USER_UPLOAD_STORAGE_BACKEND=b2": profile.USER_UPLOAD_STORAGE_BACKEND == "b2",
        "B2_ENDPOINT_URL must use HTTPS": profile.B2_ENDPOINT_URL.startswith("https://"),
        "B2_BUCKET_NAME must be set": bool(bucket),
        "B2_BUCKET_NAME contains a production marker": "prod" not in bucket,
    }
    if getattr(profile, "SS1_SITE_FIXTURE", False):
        checks.pop("GALLERY_STORAGE_BACKEND=b2")
        checks.pop("B2_BUCKET_NAME must be set")
        checks.update({
            "gallery B2 credentials must be disabled": (
                profile.GALLERY_STORAGE_BACKEND == "local" and not bucket
                and not profile.B2_ACCESS_KEY_ID and not profile.B2_SECRET_ACCESS_KEY
            ),
            "expected dedicated dev site media": profile.B2_SITE_BUCKET_NAME == SITE_BUCKET,
            "expected separate development private uploads": (
                profile.B2_PRIVATE_UPLOAD_BUCKET_NAME.startswith("lumispixel-dev-")
                and "prod" not in profile.B2_PRIVATE_UPLOAD_BUCKET_NAME.lower()
                and profile.B2_PRIVATE_UPLOAD_BUCKET_NAME != SITE_BUCKET
            ),
        })
    return [key for key, ok in checks.items() if not ok]


def validate_dev(profile):
    issues = profile_problems(profile)
    if issues:
        raise ValueError("SS1 profile blocked - " + ", ".join(issues))


def validate_storage(profile):
    """Require positive development identification before writing any preview."""
    validate_dev(profile)
    if getattr(profile, "SS1_SITE_FIXTURE", False):
        return
    buckets = (profile.B2_BUCKET_NAME, profile.B2_SITE_BUCKET_NAME,
               profile.B2_PRIVATE_UPLOAD_BUCKET_NAME)
    if len(set(buckets)) != 3 or not all(
        re.search(r"(^|[._-])dev(elopment)?([._-]|$)", bucket, re.I)
        and "prod" not in bucket.lower() for bucket in buckets
    ):
        raise ValueError("Use three distinct development-labelled B2 buckets. No preview written.")


def load_profile():
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    site = os.environ.get("SS1_SITE_FIXTURE") == "1"
    if site:
        # Windows shells may drop empty environment entries. Do not let dotenv refill them.
        os.environ.update(B2_BUCKET_NAME="", B2_ACCESS_KEY_ID="", B2_SECRET_ACCESS_KEY="")
    settings.SS1_SITE_FIXTURE = site


def configure(origin, selected, *, prepare=False):
    # Called only by the standalone entry point, before Django initializes apps.
    if settings.configured:
        raise RuntimeError("Run SS1 in its own Python process.")
    load_profile()
    # Validate the source before hardening the runtime with DEBUG=False.
    if prepare:
        validate_storage(settings)
    else:
        validate_dev(settings)
    db = settings.DATABASES["default"]
    options = db.setdefault("OPTIONS", {})
    if options.get("sslmode") not in ("verify-ca", "verify-full"):
        options["sslmode"] = "require"
    options.update(application_name="ss1-prepare" if prepare else "ss1-card-readonly", connect_timeout=10)
    db["CONN_MAX_AGE"] = 0
    settings.DEBUG = False
    settings.ALLOWED_HOSTS = ["127.0.0.1"] if not origin else [origin.removeprefix("https://")]
    settings.PUBLIC_BASE_URL = origin or f"http://{LOCAL}"
    settings.SOCIAL_PREVIEWS_ENABLED = bool(selected) or prepare
    settings.SOCIAL_PHOTO_EXPORTS_ENABLED = False
    settings.EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
    settings.CELERY_BEAT_SCHEDULE = {}
    settings.STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}
    import django
    django.setup()


@contextmanager
def read_only():
    close_old_connections()
    try:
        # Transaction-local so the setting cannot leak through the dev pool.
        with transaction.atomic(durable=True):
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute("SHOW transaction_read_only")
                if cursor.fetchone() != ("on",):
                    raise RuntimeError("Read-only transaction required.")
            yield
    finally:
        close_old_connections()


def verify(selected):
    from .models import Preview, SharingPreference
    from .service import current

    with read_only():
        Preview.objects.exists()
        SharingPreference.objects.exists()
        if selected and not current(selected.gallery, selected.version):
            raise ValueError("Gallery or cover unavailable. Check public sharing and current preview.")


def content(selected, path):
    from apps.galleries.sharing_policy import preference
    from .service import current, galleries
    from .views import image

    request = HttpRequest()
    request.method = "GET"
    request.path = path
    with read_only():
        if path == selected.cover:
            response = image(request, selected.gallery, selected.version)
            if response.status_code == 200:
                return "image/jpeg", response.content
            return None
        gallery = galleries().filter(public_id=selected.gallery).first()
        if not gallery or not current(selected.gallery, selected.version):
            return None
        tags = render_to_string("partials/gallery_social_preview.html", {"request": request, "gallery": gallery})
        if settings.PUBLIC_BASE_URL + selected.cover not in tags:
            return None
        title = gallery.name if preference(gallery, "show_title") else "LumisPixel Gallery"
        body = format_html(
            '<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>{}</title>{}</head><body><main><h1>{}</h1>'
            '<img width="100%" src="{}" alt="Gallery cover"></main></body></html>',
            title, tags, title, selected.cover,
        )
        return "text/html; charset=utf-8", body.encode()


def gateway(selected=None, origin=None):
    if origin and (not selected or not re.fullmatch(r"https://[a-z0-9-]+\.trycloudflare\.com", origin)):
        raise ValueError("An approved gallery and exact Quick Tunnel HTTPS origin are required.")
    host = origin.removeprefix("https://") if origin else LOCAL

    def application(env, start_response):
        method = env.get("REQUEST_METHOD")
        path = env.get("PATH_INFO")
        status, mime, body = "404 Not Found", "text/plain", b"Not found"
        if (env.get("HTTP_HOST") == host and method in {"GET", "HEAD"}
                and not env.get("QUERY_STRING") and not env.get("HTTP_TRANSFER_ENCODING")
                and env.get("CONTENT_LENGTH", "") in ("", "0")):
            if not origin and path == HEALTH:
                status, body = "200 OK", b"SS1 ready" if selected else b"SS1 locked"
            elif selected and path in (selected.path, selected.short_path, selected.cover):
                try:
                    result = content(selected, path)
                    if result:
                        mime, body = result
                        status = "200 OK"
                except Exception:
                    status, body = "503 Service Unavailable", b"Unavailable"
        start_response(status, [
            ("Content-Type", mime), ("Content-Length", str(len(body))),
            ("Cache-Control", "private, no-store"), ("Referrer-Policy", "no-referrer"),
            ("X-Robots-Tag", "noindex, noarchive"), ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", "default-src 'none'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'"),
        ])
        return [b"" if method == "HEAD" else body]

    return application


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--gallery", type=UUID)
    parser.add_argument("--cover", type=UUID)
    parser.add_argument("--origin")
    args = parser.parse_args()
    if bool(args.gallery) != bool(args.cover):
        parser.error("Specify both gallery and cover UUIDs, or neither.")
    selected = Selection(args.gallery, args.cover) if args.gallery else None
    try:
        from waitress import serve
        app = gateway(selected, args.origin)
        configure(args.origin, selected)
        verify(selected)
    except (ImportError, ValueError) as exc:
        parser.error(str(exc))
    print("SS1 development profile verified. Read-only database check passed.", flush=True)
    if not args.check:
        print(f"Listening on {LOCAL}. " + ("Pinned preview only." if selected else "Locked."), flush=True)
        serve(app, listen=LOCAL, threads=2, connection_limit=32, max_request_body_size=1024,
              max_request_header_size=16384, channel_timeout=30, expose_tracebacks=False)


if __name__ == "__main__":
    main()

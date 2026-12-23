"""Local governance rehearsal. Ordinary settings never import this module."""
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponseForbidden

LOOPBACK = ("127.0.0.1", "::1")


def stage_flags(stage):
    if stage not in ("off", "ownership", "review"):
        raise ImproperlyConfigured("Gallery UAT stage must be off, ownership or review.")
    return {
        "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED": stage != "off",
        "GALLERY_DELETION_REQUESTS_ENABLED": stage == "review",
        "GALLERY_ASSET_REMOVAL_ENABLED": stage == "review",
        "GALLERY_DELETION_EXECUTION_ENABLED": False,
    }


def local_flags(stage, *, debug, database, environment, storage, uploads):
    if (debug is not True or environment != "dev" or storage != "local" or uploads != "local"
            or database.get("ENGINE") != "django.db.backends.postgresql"
            or database.get("HOST") not in (*LOOPBACK, "localhost")
            or database.get("NAME") not in ("lumispixel_local", "lumispixel_uat")
            or set(database.get("OPTIONS", {})) - {"application_name", "sslmode"}):
        raise ImproperlyConfigured("Gallery UAT requires local development storage and PostgreSQL.")
    return stage_flags(stage)


def loopback_only(get_response):
    def middleware(request):
        if request.META.get("REMOTE_ADDR") not in LOOPBACK:
            return HttpResponseForbidden()
        return get_response(request)
    return middleware


def isolated_database(env):
    """Use the existing local PostgreSQL login, never its normal or test database."""
    host = env.get("TEST_DB_HOST", "127.0.0.1")
    port = env.get("TEST_DB_PORT", "5432")
    user = env.get("TEST_DB_USER", "lumispixel_test")
    password = env.get("TEST_DB_PASSWORD")
    if (host not in (*LOOPBACK, "localhost") or not user or not password
            or not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535
            or env.get("TEST_DB_NAME") == "lumispixel_uat"):
        raise ImproperlyConfigured("Gallery UAT needs a separate database and local TEST_DB credentials.")
    return {"ENGINE": "django.db.backends.postgresql", "NAME": "lumispixel_uat",
            "HOST": host, "PORT": port, "USER": user, "PASSWORD": password}

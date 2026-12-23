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

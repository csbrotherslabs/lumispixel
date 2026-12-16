import logging

from django.conf import settings
from django.db import connections, transaction
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from redis import Redis

from apps.galleries.storage import gallery_photo_storage


logger = logging.getLogger(__name__)


def _response(ok):
    response = JsonResponse({"status": "ok" if ok else "unavailable"}, status=200 if ok else 503)
    response["Cache-Control"] = "no-store"
    return response


def _database_ready():
    db = connections["default"]
    with transaction.atomic(), db.cursor() as cursor:
        if db.vendor == "postgresql":
            cursor.execute("SET LOCAL statement_timeout = '2000ms'")
        cursor.execute("SELECT 1")
        cursor.fetchone()
        if db.vendor == "postgresql":
            cursor.execute("SET LOCAL statement_timeout = DEFAULT")


def _broker_ready():
    redis_client = Redis.from_url(
        settings.CELERY_BROKER_URL,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        redis_client.ping()
    finally:
        redis_client.close()


def _storage_ready():
    if settings.GALLERY_STORAGE_BACKEND != "b2":
        return
    storage = gallery_photo_storage()
    storage.bucket.meta.client.head_bucket(Bucket=settings.B2_BUCKET_NAME)


@never_cache
def live(request):
    """Process liveness only; deliberately does not touch external dependencies."""
    return _response(True)


@never_cache
def ready(request):
    """Readiness for dependencies required to serve production traffic.

    The public response deliberately stays generic. Dependency identity and
    provider exception text belong in server-side observability, not HTTP.
    """
    for dependency, check in (
        ("database", _database_ready),
        ("celery_broker", _broker_ready),
    ):
        try:
            check()
        except Exception as exc:
            logger.error("Readiness dependency failed", extra={"dependency": dependency, "error_type": type(exc).__name__})
            return _response(False)

    return _response(True)

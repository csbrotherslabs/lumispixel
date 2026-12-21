"""Non-secret target pin for explicitly approved IP1 synthetic infrastructure."""
import hashlib
import hmac
import json
import re
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


def _get(config, name, default=""):
    return config.get(name, default)


def target_fingerprint(config):
    """Pin effective DB/pool target and storage routing, never credentials."""
    databases = _get(config, "DATABASES", {})
    targets = {
        "databases": {
            alias: {key: str(db.get(key, "")) for key in
                    ("ENGINE", "HOST", "PORT", "NAME", "USER")}
            for alias, db in databases.items()
        },
        "pooling": bool(_get(config, "DB_TRANSACTION_POOLING", False)),
        "storage": {key: str(_get(config, key)) for key in (
            "GALLERY_STORAGE_BACKEND", "GALLERY_STORAGE_ENVIRONMENT",
            "USER_UPLOAD_STORAGE_BACKEND", "B2_BUCKET_NAME",
            "B2_SITE_BUCKET_NAME", "B2_PRIVATE_UPLOAD_BUCKET_NAME",
            "B2_ENDPOINT_URL", "B2_REGION", "MEDIA_DELIVERY_BASE_URL",
            "SITE_MEDIA_DELIVERY_BASE_URL",
        )},
    }
    data = json.dumps(targets, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _production_label(value):
    return bool(re.search(r"(?:^|[^a-z0-9])(?:prod|production)(?:$|[^a-z0-9])",
                          str(value).lower()))


def _local_database(db):
    return (db["ENGINE"] == "django.db.backends.sqlite3"
            or db.get("HOST") in {"127.0.0.1", "localhost", "::1"})


def validate_targets(config, environ):
    """Require explicit approval and a pinned target before remote access."""
    if not _get(config, "DEBUG", False) or environ.get("LUMISPIXEL_IP1_SYNTHETIC") != "1":
        raise ImproperlyConfigured("IP1 requires DEBUG and LUMISPIXEL_IP1_SYNTHETIC=1.")
    if _get(config, "GALLERY_STORAGE_ENVIRONMENT") != "dev":
        raise ImproperlyConfigured("IP1 requires development media settings.")

    databases = _get(config, "DATABASES", {})
    gallery = _get(config, "GALLERY_STORAGE_BACKEND")
    uploads = _get(config, "USER_UPLOAD_STORAGE_BACKEND")
    remote_db = any(not _local_database(db) for db in databases.values())
    remote_storage = gallery != "local" or uploads != "local"
    remote = remote_db or remote_storage
    if not remote:
        return "local"
    if environ.get("LUMISPIXEL_IP1_REMOTE") != "1":
        raise ImproperlyConfigured("IP1 remote synthetic resources require LUMISPIXEL_IP1_REMOTE=1.")
    for db in databases.values():
        if not _local_database(db) and db["ENGINE"] != "django.db.backends.postgresql":
            raise ImproperlyConfigured("IP1 remote databases must be PostgreSQL.")
        if any(_production_label(db.get(key, "")) for key in ("HOST", "NAME", "USER")):
            raise ImproperlyConfigured("IP1 rejects production-labelled database targets.")
    for backend, buckets, delivery in (
        (gallery, ("B2_BUCKET_NAME",), "MEDIA_DELIVERY_BASE_URL"),
        (uploads, ("B2_SITE_BUCKET_NAME", "B2_PRIVATE_UPLOAD_BUCKET_NAME"), "SITE_MEDIA_DELIVERY_BASE_URL"),
    ):
        if backend == "local":
            continue
        if backend != "b2":
            raise ImproperlyConfigured("IP1 remote storage must be B2.")
        for key in buckets:
            bucket = _get(config, key)
            if not bucket:
                raise ImproperlyConfigured("IP1 requires configured B2 buckets.")
            if _production_label(bucket):
                # The repository's original gallery architecture uses a
                # shared bucket with private/dev/ and private/prod/ prefixes.
                # Only this exact legacy gallery target can be acknowledged;
                # never extend the exception to upload buckets or other names.
                if not (key == "B2_BUCKET_NAME"
                        and bucket == "lumispixel-production-media"
                        and environ.get("LUMISPIXEL_IP1_SHARED_GALLERY_DEV_VERIFIED") == "1"):
                    raise ImproperlyConfigured(
                        "IP1 rejects production-labelled B2 buckets unless the known shared "
                        "gallery bucket has verified development-prefix credentials and Worker isolation."
                    )
                if _get(config, delivery) not in {
                    "http://127.0.0.1:8787", "https://media-dev.lumispixel.com"
                }:
                    raise ImproperlyConfigured("IP1 shared gallery bucket requires a known development Worker endpoint.")
        for key in ("B2_ENDPOINT_URL", delivery):
            value = _get(config, key)
            # Local Wrangler gallery Worker only; B2 and site media still
            # require HTTPS. Do not accept arbitrary loopback ports or paths.
            if key == "MEDIA_DELIVERY_BASE_URL" and value == "http://127.0.0.1:8787":
                continue
            url = urlsplit(value)
            host = url.hostname or ""
            if (url.scheme != "https" or not host or url.username or url.password
                    or _production_label(host)
                    or host in {"lumispixel.com", "www.lumispixel.com", "media.lumispixel.com",
                                "site-media.lumispixel.com", "assets.lumispixel.com"}):
                raise ImproperlyConfigured("IP1 requires HTTPS non-production media endpoints.")
    pin = environ.get("LUMISPIXEL_IP1_TARGET_SHA256", "")
    if not re.fullmatch(r"[a-f0-9]{64}", pin) or not hmac.compare_digest(pin, target_fingerprint(config)):
        raise ImproperlyConfigured("IP1 target pin missing or mismatched; verify dedicated synthetic resources before pinning.")
    return "remote"


def pool_connection_age(config, environ):
    """Bounded synchronous diagnostic experiment; never alters normal settings."""
    value = environ.get("LUMISPIXEL_IP1_POOL_CONN_MAX_AGE")
    if value is None or value == "":
        return None
    if not re.fullmatch(r"[0-9]{1,2}", value) or int(value) > 60:
        raise ImproperlyConfigured("IP1 pool connection age must be between 0 and 60 seconds.")
    db = _get(config, "DATABASES", {}).get("default", {})
    if (not _get(config, "DEBUG", False)
            or not _get(config, "DB_TRANSACTION_POOLING", False)
            or db.get("ENGINE") != "django.db.backends.postgresql"
            or not db.get("DISABLE_SERVER_SIDE_CURSORS")
            or db.get("OPTIONS", {}).get("prepare_threshold", 1) is not None
            or not db.get("CONN_HEALTH_CHECKS")):
        raise ImproperlyConfigured("IP1 pool experiment requires the existing safe transaction-pooling configuration.")
    return int(value)


if __name__ == "__main__":
    from config import settings
    print(target_fingerprint(vars(settings)))

"""Explicit local runserver profile for synthetic data only."""
import os
import secrets
from pathlib import Path

from .settings import *  # noqa: F401,F403
from .gallery_uat import isolated_database, local_flags
from django.core.exceptions import ImproperlyConfigured

if any(os.environ.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")):
    raise ImproperlyConfigured("Remove PostgreSQL routing overrides for gallery UAT.")

_mode = os.environ.get("LUMISPIXEL_GALLERY_UAT_ISOLATED", "0")
if _mode not in ("0", "1"):
    raise ImproperlyConfigured("Gallery UAT isolation must be 0 or 1.")
GALLERY_UAT_ISOLATED = _mode == "1"
if GALLERY_UAT_ISOLATED:
    # Replace inherited routes before Django initializes connections and storage.
    DATABASES = {"default": isolated_database(os.environ)}
    DATABASE_URL = VISUAL_SEARCH_DATABASE_URL = ""
    DB_TRANSACTION_POOLING = False
    GALLERY_STORAGE_BACKEND = USER_UPLOAD_STORAGE_BACKEND = "local"
    STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}}
    MEDIA_ROOT = Path.home() / ".lumispixel-uat" / "media"
    PRIVATE_MEDIA_ROOT = MEDIA_ROOT.parent / "private_media"
    ROOT_URLCONF = "config.urls_gallery_uat"
    MEDIA_DELIVERY_BASE_URL = "/_gallery-uat"
    MEDIA_SIGNING_SECRET = secrets.token_urlsafe(32)
    B2_ACCESS_KEY_ID = B2_SECRET_ACCESS_KEY = B2_BUCKET_NAME = ""
    B2_SITE_ACCESS_KEY_ID = B2_SITE_SECRET_ACCESS_KEY = B2_SITE_BUCKET_NAME = ""
    B2_PRIVATE_UPLOAD_ACCESS_KEY_ID = B2_PRIVATE_UPLOAD_SECRET_ACCESS_KEY = B2_PRIVATE_UPLOAD_BUCKET_NAME = ""
    B2_ENDPOINT_URL = B2_REGION = BREVO_API_KEY = ""
    AUTH_LOGIN_THROTTLE_REDIS_ENABLED = False
    AUTH_LOGIN_THROTTLE_REDIS_URL = ""
    CELERY_TASK_ALWAYS_EAGER = False
    # Celery also checks these environment variables before Django settings.
    os.environ.update(CELERY_BROKER_URL="memory://", CELERY_RESULT_BACKEND="cache+memory://",
                      CELERY_BROKER_READ_URL="memory://", CELERY_BROKER_WRITE_URL="memory://")

globals().update(local_flags(
    os.environ.get("LUMISPIXEL_GALLERY_UAT_STAGE", "off"),
    debug=DEBUG, database=DATABASES["default"], environment=GALLERY_STORAGE_ENVIRONMENT,
    storage=GALLERY_STORAGE_BACKEND, uploads=USER_UPLOAD_STORAGE_BACKEND,
))
ALLOWED_HOSTS = ["127.0.0.1", "[::1]", "localhost"]
MIDDLEWARE = ["config.gallery_uat.loopback_only", *MIDDLEWARE]
SESSION_COOKIE_NAME = "lp_gallery_uat"
CSRF_COOKIE_NAME = "lp_gallery_uat_csrf"
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
STORAGES = {**STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
EMAIL_DEV_LIVE_ENABLED = EMAIL_BREVO_PRODUCTION_ENABLED = False
TRANSACTIONAL_EMAIL_TRANSPORT = "smtp"
VISUAL_SEARCH_SEMANTIC_ENABLED = VISUAL_SEARCH_FACE_INDEXING_ENABLED = VISUAL_SEARCH_SELFIE_API_ENABLED = False

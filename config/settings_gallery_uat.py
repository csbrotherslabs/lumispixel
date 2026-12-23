"""Explicit local runserver profile for synthetic data only."""
import os

from .settings import *  # noqa: F401,F403
from .gallery_uat import local_flags
from django.core.exceptions import ImproperlyConfigured

if any(os.environ.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")):
    raise ImproperlyConfigured("Remove PostgreSQL routing overrides for gallery UAT.")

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

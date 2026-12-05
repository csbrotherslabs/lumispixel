"""Local-only PostgreSQL 18 migration rehearsal; never deploy these settings."""
import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

if os.environ.get("LUMISPIXEL_MIGRATION_VALIDATION") != "1":
    raise ImproperlyConfigured("Explicit migration rehearsal opt-in required.")
password = os.environ.get("LUMISPIXEL_MIGRATION_DB_PASSWORD")
if not password:
    raise ImproperlyConfigured("Migration database password required.")

# Set before importing base settings; do not load the developer .env.
os.environ.update({
    "PYTHON_DOTENV_DISABLED": "1",
    "DJANGO_DEBUG": "True",
    "DATABASE_URL": "",
    "DB_TRANSACTION_POOLING": "0",
    "LUMISPIXEL_TEST_SQLITE": "False",
    "TEST_DB_HOST": "127.0.0.1",
    "TEST_DB_PORT": "5433",
    "TEST_DB_NAME": "lumispixel_migration_validation",
    "TEST_DB_USER": "lumispixel_migration_user",
    "TEST_DB_PASSWORD": password,
    "GALLERY_STORAGE_BACKEND": "local",
    "GALLERY_STORAGE_ENVIRONMENT": "dev",
    "USER_UPLOAD_STORAGE_BACKEND": "local",
})
from .settings_test import *  # noqa: F403,F401,E402

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": "127.0.0.1", "PORT": "5433",
    "NAME": "lumispixel_migration_validation",
    "USER": "lumispixel_migration_user", "PASSWORD": password,
    "CONN_MAX_AGE": 0,
    "OPTIONS": {"sslmode": "disable", "application_name": "lumispixel-migration-validation"},
}}
MIGRATION_DATA_ROOT = Path.home() / "LumisPixelTestData" / "migration-validation"
MEDIA_ROOT = MIGRATION_DATA_ROOT / "media"
PRIVATE_MEDIA_ROOT = MIGRATION_DATA_ROOT / "private"
EMAIL_HOST = EMAIL_HOST_USER = EMAIL_HOST_PASSWORD = ""
MEDIA_DELIVERY_BASE_URL = SITE_MEDIA_DELIVERY_BASE_URL = ""
VISUAL_SEARCH_SEMANTIC_ENABLED = VISUAL_SEARCH_FACE_INDEXING_ENABLED = VISUAL_SEARCH_SELFIE_API_ENABLED = False
CELERY_BEAT_SCHEDULE = {}

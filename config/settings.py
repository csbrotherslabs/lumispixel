"""Django settings for the LumisPixel project."""
import os
import sys
from pathlib import Path
import dj_database_url
from dotenv import load_dotenv

from .gallery_activation import gallery_flags, local_blockers

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

def env_bool(name, default=False):
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "t", "yes", "y", "on"}

def env_list(name, default=None):
    value = os.getenv(name)
    return (default or []) if value is None else [item.strip() for item in value.split(",") if item.strip()]

DEBUG = env_bool("DJANGO_DEBUG", True)
# Browser support mutations carry signed nonces/versions. Temporary legacy compatibility is explicit.
SUPPORT_REQUIRE_SIGNED_MUTATIONS = env_bool("SUPPORT_REQUIRE_SIGNED_MUTATIONS", not DEBUG)
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "django-insecure-development-only-change-me")
if not DEBUG and SECRET_KEY == "django-insecure-development-only-change-me":
    raise RuntimeError("DJANGO_SECRET_KEY must be set in production.")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ["localhost", "127.0.0.1"] if DEBUG else ["lumispixel.com", "www.lumispixel.com"])
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", [] if DEBUG else ["https://lumispixel.com", "https://www.lumispixel.com"])
PUBLIC_BASE_URL = os.getenv("DJANGO_PUBLIC_BASE_URL", "" if DEBUG else "https://lumispixel.com").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "storages", "apps.core.apps.CoreConfig", "apps.accounts.apps.AccountsConfig", "apps.photographers.apps.PhotographersConfig", "apps.clients.apps.ClientsConfig",
    "apps.social_previews.apps.SocialPreviewsConfig",
    "apps.galleries.apps.GalleriesConfig", "apps.ai_engine.apps.AiEngineConfig", "apps.broker.apps.BrokerConfig", "apps.marketplace.apps.MarketplaceConfig",
    "apps.billing.apps.BillingConfig", "apps.notifications.apps.NotificationsConfig", "apps.automation.apps.AutomationConfig", "apps.dashboard.apps.DashboardConfig", "apps.internal_ops.apps.InternalOpsConfig",
    "apps.workflows.apps.WorkflowsConfig", "apps.api.apps.ApiConfig", "apps.visual_search.apps.VisualSearchConfig",
]
# Semantic discovery is independently approved and always opt-in per gallery.
VISUAL_SEARCH_SEMANTIC_ENABLED = env_bool("VISUAL_SEARCH_SEMANTIC_ENABLED", False)
VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED = env_bool("VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED", False)
VISUAL_SEARCH_SEMANTIC_MODEL_PATH = os.getenv("VISUAL_SEARCH_SEMANTIC_MODEL_PATH", "")
VISUAL_SEARCH_SEMANTIC_MODEL_VERSION = os.getenv("VISUAL_SEARCH_SEMANTIC_MODEL_VERSION", "clip-v1")
CELERY_IMPORTS = ("apps.visual_search.semantic_tasks", "apps.visual_search.query_tasks")
VISUAL_SEARCH_QUERY_BACKEND = os.getenv("VISUAL_SEARCH_QUERY_BACKEND", "local" if DEBUG else "celery")
if VISUAL_SEARCH_QUERY_BACKEND not in {"local", "celery"}:
    raise RuntimeError("VISUAL_SEARCH_QUERY_BACKEND must be local or celery.")
VISUAL_SEARCH_QUERY_TIMEOUT = float(os.getenv("VISUAL_SEARCH_QUERY_TIMEOUT", "10"))
if not 0 < VISUAL_SEARCH_QUERY_TIMEOUT <= 20:
    raise RuntimeError("VISUAL_SEARCH_QUERY_TIMEOUT must be between 0 and 20 seconds.")
from config.ai_task_routing import ai_task_routes

# Enable on every producer only after the dedicated consumer is ready.
CELERY_AI_QUEUES_ENABLED = env_bool("CELERY_AI_QUEUES_ENABLED", False)

VISUAL_SEARCH_FACE_INDEXING_ENABLED = env_bool("VISUAL_SEARCH_FACE_INDEXING_ENABLED", False)
VISUAL_SEARCH_SELFIE_API_ENABLED = env_bool("VISUAL_SEARCH_SELFIE_API_ENABLED", False)
VISUAL_SEARCH_FACE_MODEL_VERSION = os.getenv("VISUAL_SEARCH_FACE_MODEL_VERSION", "arcface-buffalo-l-v1")
VISUAL_SEARCH_DATABASE_URL = os.getenv("VISUAL_SEARCH_DATABASE_URL", "")
VISUAL_SEARCH_MODEL_PATH = os.getenv("VISUAL_SEARCH_MODEL_PATH", "")
VISUAL_SEARCH_MODEL_PACK = os.getenv("VISUAL_SEARCH_MODEL_PACK", "buffalo_l")
VISUAL_SEARCH_MAX_IMAGE_PIXELS = int(os.getenv("VISUAL_SEARCH_MAX_IMAGE_PIXELS", "50000000"))

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.static_cache_policy.DynamicCacheBoundaryMiddleware",
    "apps.core.observability.RequestIDMiddleware",
    "apps.core.public_performance.PublicPerformanceMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.dashboard.studio_middleware.StudioLegacyMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True, "OPTIONS": {"builtins": ["apps.dashboard.workspace_url_tags"], "context_processors": ["django.template.context_processors.request", "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages", "apps.core.context_processors.marketing_pricing", "apps.core.context_processors.studio_navigation", "apps.internal_ops.context_processors.internal_workspace"], "libraries": {"notification_tags": "apps.notifications.templatetags.notification_tags", "theme_preview_media": "apps.photographers.templatetags.theme_preview_media"}}}]
# The supervised local server runs without Django's template change watcher.
if DEBUG and "runserver" in sys.argv and "--noreload" in sys.argv:
    TEMPLATES[0]["APP_DIRS"] = False
    TEMPLATES[0]["OPTIONS"]["loaders"] = [
        "django.template.loaders.filesystem.Loader",
        "django.template.loaders.app_directories.Loader",
    ]
WSGI_APPLICATION = "config.wsgi.application"

DATABASE_URL = os.getenv("DATABASE_URL")
DB_TRANSACTION_POOLING = env_bool("DB_TRANSACTION_POOLING", False)
if DB_TRANSACTION_POOLING:
    if not DATABASE_URL or not os.getenv("DB_POOL_URL"):
        raise RuntimeError("Transaction pooling requires DATABASE_URL and DB_POOL_URL.")
    DATABASE_URL = os.environ["DB_POOL_URL"]
if DATABASE_URL:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=int(os.getenv("DB_CONN_MAX_AGE", "0" if DEBUG else "60")), conn_health_checks=True, ssl_require=env_bool("DB_SSL_REQUIRE", not DEBUG))}
    if DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql":
        DATABASES["default"].setdefault("OPTIONS", {}).setdefault(
            "application_name", os.getenv("DB_APPLICATION_NAME") or ("lumispixel-dev" if DEBUG else "lumispixel-prod")
        )
    if DB_TRANSACTION_POOLING:
        db = DATABASES["default"]
        if db["ENGINE"] != "django.db.backends.postgresql":
            raise RuntimeError("Transaction pooling requires PostgreSQL.")
        from .db_connection_policy import pool_client_age
        # Opt in only after validating synchronous WSGI worker/pool capacity.
        db["CONN_MAX_AGE"] = pool_client_age(os.environ)
        db["DISABLE_SERVER_SIDE_CURSORS"] = True
        db["OPTIONS"]["prepare_threshold"] = None
elif DEBUG:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
else:
    raise RuntimeError("DATABASE_URL must be set in production.")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"}, {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"}, {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE_BACKEND = os.getenv("DJANGO_STATICFILES_STORAGE", "whitenoise.storage.CompressedManifestStaticFilesStorage")
PRODUCTION_STATICFILES_STORAGE_BACKEND = "whitenoise.storage.CompressedManifestStaticFilesStorage"
if not DEBUG and STATICFILES_STORAGE_BACKEND != PRODUCTION_STATICFILES_STORAGE_BACKEND:
    raise RuntimeError("Production requires WhiteNoise CompressedManifestStaticFilesStorage.")
STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": STATICFILES_STORAGE_BACKEND}}
# Only unversioned assets use this TTL; manifest-hashed files are immutable.
WHITENOISE_MAX_AGE = int(os.getenv("WHITENOISE_MAX_AGE", "0" if DEBUG else "300"))
if not 0 <= WHITENOISE_MAX_AGE <= 3600:
    raise RuntimeError("WHITENOISE_MAX_AGE must be between 0 and 3600 seconds.")
# Retain originals for legacy hard-coded URLs.
WHITENOISE_KEEP_ONLY_HASHED_FILES = False
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"

SOCIAL_PREVIEWS_ENABLED = env_bool("SOCIAL_PREVIEWS_ENABLED", False)
SOCIAL_PHOTO_EXPORTS_ENABLED = env_bool("SOCIAL_PHOTO_EXPORTS_ENABLED", True)
GALLERY_STORAGE_BACKEND = os.getenv("GALLERY_STORAGE_BACKEND", "local").strip().lower()
if GALLERY_STORAGE_BACKEND not in {"local", "b2"}:
    raise RuntimeError("GALLERY_STORAGE_BACKEND must be one of: local, b2.")
GALLERY_STORAGE_ENVIRONMENT = os.getenv("GALLERY_STORAGE_ENVIRONMENT", "dev" if DEBUG else "prod").strip().lower()
if GALLERY_STORAGE_ENVIRONMENT not in {"dev", "prod"}:
    raise RuntimeError("GALLERY_STORAGE_ENVIRONMENT must be either 'dev' or 'prod'.")
B2_ACCESS_KEY_ID = os.getenv("B2_ACCESS_KEY_ID", "")
B2_SECRET_ACCESS_KEY = os.getenv("B2_SECRET_ACCESS_KEY", "")
B2_BUCKET_NAME = os.getenv("B2_BUCKET_NAME", "")
B2_REGION = os.getenv("B2_REGION", "")
B2_ENDPOINT_URL = os.getenv("B2_ENDPOINT_URL", "").rstrip("/")
B2_SIGNED_URL_TTL = int(os.getenv("B2_SIGNED_URL_TTL", "900"))
B2_CONNECT_TIMEOUT_SECONDS = int(os.getenv("B2_CONNECT_TIMEOUT_SECONDS", "5"))
B2_READ_TIMEOUT_SECONDS = int(os.getenv("B2_READ_TIMEOUT_SECONDS", "30"))
B2_MAX_ATTEMPTS = int(os.getenv("B2_MAX_ATTEMPTS", "4"))
if B2_CONNECT_TIMEOUT_SECONDS <= 0 or B2_READ_TIMEOUT_SECONDS <= 0:
    raise RuntimeError("B2 network timeouts must be positive.")
if B2_MAX_ATTEMPTS < 1 or B2_MAX_ATTEMPTS > 10:
    raise RuntimeError("B2_MAX_ATTEMPTS must be between 1 and 10.")
B2_MULTIPART_SIGNED_URL_TTL = int(os.getenv("B2_MULTIPART_SIGNED_URL_TTL", "900"))
B2_MULTIPART_STALE_AFTER_SECONDS = int(os.getenv("B2_MULTIPART_STALE_AFTER_SECONDS", str(24 * 60 * 60)))
B2_MULTIPART_MIN_PART_BYTES = 5 * 1024**2
B2_MULTIPART_MAX_PARTS = 10000
GALLERY_STORAGE_DELETION_MAX_ATTEMPTS = int(os.getenv("GALLERY_STORAGE_DELETION_MAX_ATTEMPTS", "10"))
if GALLERY_STORAGE_DELETION_MAX_ATTEMPTS < 1:
    raise RuntimeError("GALLERY_STORAGE_DELETION_MAX_ATTEMPTS must be positive.")
MEDIA_DELIVERY_BASE_URL = os.getenv("MEDIA_DELIVERY_BASE_URL", "https://media-dev.lumispixel.com" if GALLERY_STORAGE_ENVIRONMENT == "dev" else "https://media.lumispixel.com").rstrip("/")
MEDIA_SIGNING_SECRET = os.getenv("MEDIA_SIGNING_SECRET", "")
MEDIA_SIGNED_URL_TTL = int(os.getenv("MEDIA_SIGNED_URL_TTL", "900"))
if MEDIA_SIGNED_URL_TTL <= 0 or MEDIA_SIGNED_URL_TTL > 3600:
    raise RuntimeError("MEDIA_SIGNED_URL_TTL must be between 1 and 3600 seconds.")
if GALLERY_STORAGE_BACKEND == "b2" and not all([B2_ACCESS_KEY_ID, B2_SECRET_ACCESS_KEY, B2_BUCKET_NAME, B2_REGION, B2_ENDPOINT_URL]):
    raise RuntimeError("B2_ACCESS_KEY_ID, B2_SECRET_ACCESS_KEY, B2_BUCKET_NAME, B2_REGION, and B2_ENDPOINT_URL are required when GALLERY_STORAGE_BACKEND=b2.")
if not DEBUG:
    if GALLERY_STORAGE_BACKEND != "b2": raise RuntimeError("Production requires GALLERY_STORAGE_BACKEND=b2.")
    if GALLERY_STORAGE_ENVIRONMENT != "prod": raise RuntimeError("Production requires GALLERY_STORAGE_ENVIRONMENT=prod.")
    if not MEDIA_DELIVERY_BASE_URL.startswith("https://"): raise RuntimeError("Production MEDIA_DELIVERY_BASE_URL must use HTTPS.")
    if not MEDIA_SIGNING_SECRET: raise RuntimeError("MEDIA_SIGNING_SECRET is required for production signed media delivery.")
    if len(MEDIA_SIGNING_SECRET) < 32: raise RuntimeError("MEDIA_SIGNING_SECRET must be at least 32 characters in production.")

# Rollout switch: copy existing uploads before enabling B2 on each environment.
USER_UPLOAD_STORAGE_BACKEND = os.getenv("USER_UPLOAD_STORAGE_BACKEND", "local").lower()
if USER_UPLOAD_STORAGE_BACKEND not in {"local", "b2"}:
    raise RuntimeError("USER_UPLOAD_STORAGE_BACKEND must be local or b2.")
B2_SITE_BUCKET_NAME = os.getenv("B2_SITE_BUCKET_NAME", "")
B2_PRIVATE_UPLOAD_BUCKET_NAME = os.getenv("B2_PRIVATE_UPLOAD_BUCKET_NAME", "")
B2_SITE_ACCESS_KEY_ID = os.getenv("B2_SITE_ACCESS_KEY_ID", "")
B2_SITE_SECRET_ACCESS_KEY = os.getenv("B2_SITE_SECRET_ACCESS_KEY", "")
B2_PRIVATE_UPLOAD_ACCESS_KEY_ID = os.getenv("B2_PRIVATE_UPLOAD_ACCESS_KEY_ID", "")
B2_PRIVATE_UPLOAD_SECRET_ACCESS_KEY = os.getenv("B2_PRIVATE_UPLOAD_SECRET_ACCESS_KEY", "")
SITE_MEDIA_DELIVERY_BASE_URL = os.getenv("SITE_MEDIA_DELIVERY_BASE_URL", "").rstrip("/")
if USER_UPLOAD_STORAGE_BACKEND == "b2":
    if not all([B2_SITE_BUCKET_NAME, B2_PRIVATE_UPLOAD_BUCKET_NAME,
                B2_SITE_ACCESS_KEY_ID, B2_SITE_SECRET_ACCESS_KEY,
                B2_PRIVATE_UPLOAD_ACCESS_KEY_ID, B2_PRIVATE_UPLOAD_SECRET_ACCESS_KEY,
                B2_REGION, B2_ENDPOINT_URL, SITE_MEDIA_DELIVERY_BASE_URL]):
        raise RuntimeError("B2 user upload buckets, credentials, endpoint and site delivery URL are required.")
    if not B2_ENDPOINT_URL.startswith("https://") or not SITE_MEDIA_DELIVERY_BASE_URL.startswith("https://"):
        raise RuntimeError("B2 user upload endpoints must use HTTPS.")
    if B2_SITE_BUCKET_NAME in {B2_PRIVATE_UPLOAD_BUCKET_NAME, B2_BUCKET_NAME}:
        raise RuntimeError("Site media must use a separate bucket from restricted uploads and galleries.")
    if not all(name.startswith(f"lumispixel-{GALLERY_STORAGE_ENVIRONMENT}-")
               for name in (B2_SITE_BUCKET_NAME, B2_PRIVATE_UPLOAD_BUCKET_NAME)):
        raise RuntimeError("User upload bucket names must match the dev/prod environment.")
    STORAGES["default"] = {"BACKEND": "apps.core.upload_storage.UserUploadStorage"}
    STORAGES["contract_documents"] = {"BACKEND": "apps.core.upload_storage.UploadB2Storage"}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:post-login-redirect"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = int(os.getenv("DJANGO_SESSION_COOKIE_AGE", str(14 * 24 * 60 * 60)))
SESSION_SAVE_EVERY_REQUEST = False
LOGOUT_REDIRECT_URL = "core:index"

TRANSACTIONAL_EMAIL_TRANSPORT = os.getenv("TRANSACTIONAL_EMAIL_TRANSPORT", "smtp").strip().lower()
BREVO_WEBHOOK_TOKEN = os.getenv("BREVO_WEBHOOK_TOKEN", "")
EMAIL_BACKEND = os.getenv("DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend" if DEBUG else "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.getenv("DJANGO_EMAIL_HOST", "email-smtp.us-east-1.amazonaws.com")
EMAIL_PORT = int(os.getenv("DJANGO_EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("DJANGO_EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("DJANGO_EMAIL_USE_SSL", False)
DEFAULT_FROM_EMAIL = os.getenv("DJANGO_DEFAULT_FROM_EMAIL", "LumisPixel <noreply@lumispixel.com>")
SERVER_EMAIL = os.getenv("DJANGO_SERVER_EMAIL", DEFAULT_FROM_EMAIL)
EMAIL_VERIFICATION_TIMEOUT_SECONDS = int(os.getenv("EMAIL_VERIFICATION_TIMEOUT_SECONDS", str(24 * 60 * 60)))
if EMAIL_VERIFICATION_TIMEOUT_SECONDS <= 0 or EMAIL_VERIFICATION_TIMEOUT_SECONDS > 7 * 24 * 60 * 60:
    raise RuntimeError("EMAIL_VERIFICATION_TIMEOUT_SECONDS must be between 1 second and 7 days.")
if not DEBUG:
    if not ALLOWED_HOSTS: raise RuntimeError("DJANGO_ALLOWED_HOSTS must not be empty in production.")
    if not CSRF_TRUSTED_ORIGINS or any(not origin.startswith("https://") for origin in CSRF_TRUSTED_ORIGINS): raise RuntimeError("DJANGO_CSRF_TRUSTED_ORIGINS must contain HTTPS origins in production.")
    if not PUBLIC_BASE_URL.startswith("https://"): raise RuntimeError("DJANGO_PUBLIC_BASE_URL must use HTTPS in production.")
    if not DATABASE_URL or not DATABASE_URL.lower().startswith(("postgresql://", "postgres://")): raise RuntimeError("Production DATABASE_URL must use PostgreSQL.")
    if not B2_ENDPOINT_URL.startswith("https://"): raise RuntimeError("Production B2_ENDPOINT_URL must use HTTPS.")
    if TRANSACTIONAL_EMAIL_TRANSPORT == "smtp" or EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend":
        if not EMAIL_HOST or not EMAIL_HOST_USER or not EMAIL_HOST_PASSWORD: raise RuntimeError("Production SMTP host and credentials are required.")
        if EMAIL_USE_TLS == EMAIL_USE_SSL: raise RuntimeError("Production email must enable exactly one of TLS or SSL.")

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)
if not DEBUG:
    for setting_name, redis_url in {"CELERY_BROKER_URL": CELERY_BROKER_URL, "CELERY_RESULT_BACKEND": CELERY_RESULT_BACKEND}.items():
        if not redis_url.startswith("rediss://"): raise RuntimeError(f"{setting_name} must use rediss:// in production.")
# Authentication admission is isolated from Celery and the default cache.
# Never implicitly connect to the broker or activate the shared limiter.
_auth_throttle_enabled = os.getenv("AUTH_LOGIN_THROTTLE_REDIS_ENABLED", "0").strip().lower()
if _auth_throttle_enabled not in {"0", "1", "false", "true", "no", "yes", "off", "on"}:
    raise RuntimeError("AUTH_LOGIN_THROTTLE_REDIS_ENABLED requires an explicit boolean.")
AUTH_LOGIN_THROTTLE_REDIS_ENABLED = _auth_throttle_enabled in {"1", "true", "yes", "on"}
AUTH_LOGIN_THROTTLE_REDIS_URL = os.getenv("AUTH_LOGIN_THROTTLE_REDIS_URL", "")
AUTH_LOGIN_TRUSTED_PROXY_CIDRS = env_list("AUTH_LOGIN_TRUSTED_PROXY_CIDRS")
from .auth_throttle_policy import proxy_networks, redis_connection_policy
proxy_networks(AUTH_LOGIN_TRUSTED_PROXY_CIDRS)
if AUTH_LOGIN_THROTTLE_REDIS_ENABLED:
    redis_connection_policy(AUTH_LOGIN_THROTTLE_REDIS_URL, debug=DEBUG)
    if not DEBUG and not AUTH_LOGIN_TRUSTED_PROXY_CIDRS:
        raise RuntimeError("AUTH_LOGIN_TRUSTED_PROXY_CIDRS must identify approved production ingress peers before shared login admission is enabled.")

# Opt-in routing permits a coordinated rollout with dedicated consumers.
CELERY_DEDICATED_QUEUES_ENABLED = env_bool("CELERY_DEDICATED_QUEUES_ENABLED", False)
CELERY_TASK_DEFAULT_QUEUE = "celery"
CELERY_TASK_ROUTES = {
    "apps.automation.tasks.reconcile_jobs": {"queue": "celery"},
    "apps.automation.tasks.reconcile_operational_exceptions": {"queue": "celery"},
    "apps.automation.tasks.reconcile_support_notifications": {"queue": "celery"},
    "apps.automation.tasks.*": {"queue": "automation"},
    "apps.social_previews.tasks.*": {"queue": "media"},
    "apps.galleries.tasks.generate_gallery_photo_derivatives": {"queue": "media"},
    "apps.galleries.tasks.reconcile_gallery_covers": {"queue": "media"},
    "apps.galleries.tasks.generate_gallery_cover_derivatives": {"queue": "media"},
    "apps.visual_search.tasks.process_face_index_job": {"queue": "visual_index"},
    "apps.visual_search.semantic_tasks.index_semantic_photo": {"queue": "visual_index"},
    "apps.visual_search.semantic_tasks.index_semantic_gallery": {"queue": "visual_index"},
} if CELERY_DEDICATED_QUEUES_ENABLED else {}

# Production AI consumers own every visual-search route when explicitly enabled.
# Remove overlapping exact routes (Celery resolves exact names before wildcards).
if CELERY_AI_QUEUES_ENABLED:
    CELERY_TASK_ROUTES = {
        task: route for task, route in CELERY_TASK_ROUTES.items()
        if not task.startswith("apps.visual_search.")
    }
    CELERY_TASK_ROUTES.update(ai_task_routes(True))

CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_ACKS_ON_FAILURE_OR_TIMEOUT = False
CELERY_WORKER_PREFETCH_MULTIPLIER = int(os.getenv("CELERY_WORKER_PREFETCH_MULTIPLIER", "1"))
CELERY_TASK_SOFT_TIME_LIMIT = int(os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", "1500"))
CELERY_TASK_TIME_LIMIT = int(os.getenv("CELERY_TASK_TIME_LIMIT", "1800"))
if CELERY_TASK_SOFT_TIME_LIMIT <= 0 or CELERY_TASK_TIME_LIMIT <= CELERY_TASK_SOFT_TIME_LIMIT: raise RuntimeError("CELERY_TASK_TIME_LIMIT must be greater than CELERY_TASK_SOFT_TIME_LIMIT.")
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BROKER_CONNECTION_RETRY = True
CELERY_BROKER_CONNECTION_MAX_RETRIES = int(os.getenv("CELERY_BROKER_CONNECTION_MAX_RETRIES", "20"))
if CELERY_BROKER_CONNECTION_MAX_RETRIES < 0: raise RuntimeError("CELERY_BROKER_CONNECTION_MAX_RETRIES must be non-negative.")
CELERY_VISIBILITY_TIMEOUT = int(os.getenv("CELERY_VISIBILITY_TIMEOUT", "3600"))
if CELERY_VISIBILITY_TIMEOUT <= CELERY_TASK_TIME_LIMIT: raise RuntimeError("CELERY_VISIBILITY_TIMEOUT must be greater than CELERY_TASK_TIME_LIMIT so Redis cannot redeliver a task while a worker may still be executing it.")
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": CELERY_VISIBILITY_TIMEOUT}
CELERY_RESULT_EXPIRES = int(os.getenv("CELERY_RESULT_EXPIRES", "86400"))
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_BEAT_SCHEDULE = {
    "reconcile-transactional-email-outbox": {"task": "apps.notifications.tasks.reconcile_pending_transactional_emails", "schedule": 60.0},
    "reconcile-professional-assignments": {"task": "apps.notifications.tasks.reconcile_professional_assignment_events", "schedule": 300.0},
    "reconcile-support-notifications": {"task": "apps.automation.tasks.reconcile_support_notifications", "schedule": 60.0},
    "reconcile-platform-automation-jobs": {"task": "apps.automation.tasks.reconcile_jobs", "schedule": 300.0},
    "iw12-reconcile-operational-exceptions": {"task": "apps.automation.tasks.reconcile_operational_exceptions", "schedule": 300.0, "options": {"expires": 240}},
    "scan-platform-automation-jobs": {"task": "apps.automation.tasks.scan_due_jobs", "schedule": 60.0},
    "reconcile-vector-purges": {"task": "apps.visual_search.tasks.reconcile_vector_purges", "schedule": 300.0},
    "reconcile-face-index": {"task": "apps.visual_search.tasks.reconcile_face_index", "schedule": 3600.0},
    "scan-inbox-notification-reminders": {"task": "apps.notifications.tasks.scan_notification_reminders", "schedule": 3600.0},
    "reconcile-workflow-dispatch": {"task": "apps.workflows.tasks.reconcile_workflow_dispatch", "schedule": 300.0},
    "scan-scheduled-workflow-automations": {"task": "apps.workflows.tasks.scan_scheduled_automations", "schedule": 3600.0},
    "cleanup-stale-gallery-multipart-uploads": {"task": "apps.galleries.tasks.cleanup_stale_gallery_multipart_uploads", "schedule": 3600.0},
    "cleanup-gallery-storage-objects": {"task": "apps.galleries.tasks.cleanup_gallery_storage_objects", "schedule": 3600.0},
}
GALLERY_COVER_RECONCILIATION_ENABLED = env_bool("GALLERY_COVER_RECONCILIATION_ENABLED", False)
if GALLERY_COVER_RECONCILIATION_ENABLED:
    CELERY_BEAT_SCHEDULE["reconcile-gallery-covers"] = {
        "task": "apps.galleries.tasks.reconcile_gallery_covers",
        "schedule": 21600.0, "options": {"expires": 1800},
    }

if SOCIAL_PREVIEWS_ENABLED:
    CELERY_BEAT_SCHEDULE["reconcile-social-previews"] = {
        "task": "apps.social_previews.tasks.reconcile", "schedule": 21600.0, "options": {"expires": 1800},
    }

IW5_AGGREGATION_ENABLED = env_bool("IW5_AGGREGATION_ENABLED", False)
if IW5_AGGREGATION_ENABLED:
    CELERY_BEAT_SCHEDULE["iw5-executive-aggregation"] = {
        "task": "apps.internal_ops.tasks.aggregate_intelligence", "schedule": 900.0,
    }
# Customer directory metrics use a separate, bounded population snapshot.
IW6_CUSTOMER_SNAPSHOT_ENABLED = env_bool("IW6_CUSTOMER_SNAPSHOT_ENABLED", False)
if IW6_CUSTOMER_SNAPSHOT_ENABLED:
    CELERY_BEAT_SCHEDULE["iw6-customer-command-snapshot"] = {
        "task": "apps.internal_ops.tasks.refresh_customer_snapshot", "schedule": 900.0,
        "options": {"expires": 600},
    }
    CELERY_BEAT_SCHEDULE["iw6-customer-segment-snapshot"] = {
        "task": "apps.internal_ops.tasks.refresh_customer_segment_snapshot", "schedule": 900.0,
        "options": {"expires": 600},
    }
IW10_WORKER_OBSERVATION_ENABLED = env_bool("IW10_WORKER_OBSERVATION_ENABLED", False)
if IW10_WORKER_OBSERVATION_ENABLED:
    CELERY_BEAT_SCHEDULE["iw10-worker-observation"] = {
        "task": "apps.internal_ops.tasks.observe_ai_workers", "schedule": 120.0,
    }
# IW11: periodic probes are opt-in; queued employee requests are processed independently.
IW11_MONITORING_ENABLED = env_bool("IW11_MONITORING_ENABLED", False)
# Each source has independent least-privilege signing credentials. Empty disables ingestion.
IW11_EXTERNAL_AVAILABILITY_SECRET = os.getenv("IW11_EXTERNAL_AVAILABILITY_SECRET", "")
IW11_EXTERNAL_HOST_SECRET = os.getenv("IW11_EXTERNAL_HOST_SECRET", "")
IW11_EXTERNAL_PROVIDER_SECRET = os.getenv("IW11_EXTERNAL_PROVIDER_SECRET", "")
IW11_EXTERNAL_CDN_ENABLED = env_bool("IW11_EXTERNAL_CDN_ENABLED", False)
_iw11_keys = [key for key in (IW11_EXTERNAL_AVAILABILITY_SECRET, IW11_EXTERNAL_HOST_SECRET,
                             IW11_EXTERNAL_PROVIDER_SECRET) if key]
if any(len(key.encode("utf-8")) < 32 or key == SECRET_KEY for key in _iw11_keys) or len(set(_iw11_keys)) != len(_iw11_keys):
    raise RuntimeError("IW11 external evidence requires distinct signing keys of at least 32 bytes.")

# Loopback probe and Redis list inspection are separately opt-in.
IW11_APPLICATION_PROBE_PORT = int(os.getenv("IW11_APPLICATION_PROBE_PORT", "0"))
IW11_QUEUE_OBSERVATION_ENABLED = env_bool("IW11_QUEUE_OBSERVATION_ENABLED", False)
IW11_REDIS_CAPACITY_ENABLED = env_bool("IW11_REDIS_CAPACITY_ENABLED", False)
if not 0 <= IW11_APPLICATION_PROBE_PORT <= 65535:
    raise RuntimeError("Invalid IW11 loopback probe port.")
IW11_MONITOR_INTERVAL_SECONDS = int(os.getenv("IW11_MONITOR_INTERVAL_SECONDS", "60"))
IW11_MONITOR_RETENTION_DAYS = int(os.getenv("IW11_MONITOR_RETENTION_DAYS", "30"))
if not 30 <= IW11_MONITOR_INTERVAL_SECONDS <= 120 or not 7 <= IW11_MONITOR_RETENTION_DAYS <= 90:
    raise RuntimeError("Invalid IW11 monitoring interval or retention configuration.")
CELERY_BEAT_SCHEDULE["iw11-system-monitor-dispatch"] = {
    "task": "apps.internal_ops.tasks.monitor_system_health", "schedule": 30.0, "options": {"expires": 30},
}
CELERY_BEAT_SCHEDULE["iw11-system-incidents"] = {
    "task": "apps.internal_ops.tasks.process_system_incidents", "schedule": 60.0, "options": {"expires": 60},
}
IW11_RELIABILITY_ENABLED = env_bool("IW11_RELIABILITY_ENABLED", False)
if IW11_RELIABILITY_ENABLED:
    CELERY_BEAT_SCHEDULE["iw11-reliability-rollups"] = {
        "task": "apps.internal_ops.tasks.aggregate_system_reliability", "schedule": 900.0, "options": {"expires": 600},
    }
if IW11_MONITORING_ENABLED:
    CELERY_BEAT_SCHEDULE["iw11-system-monitor-retention"] = {
        "task": "apps.internal_ops.tasks.prune_system_health", "schedule": 3600.0, "options": {"expires": 600},
    }
FREE_STORAGE_LIMIT_BYTES = int(os.getenv("FREE_STORAGE_LIMIT_BYTES", str(50 * 1024**3)))
MAX_GALLERY_UPLOAD_BYTES = int(os.getenv("MAX_GALLERY_UPLOAD_BYTES", str(150 * 1024**2)))
MAX_GALLERY_IMAGE_PIXELS = int(os.getenv("MAX_GALLERY_IMAGE_PIXELS", "100000000"))

# Independently opt-in public performance diagnostics; no visitor uploads.
PUBLIC_PERFORMANCE_TIMING = env_bool("PUBLIC_PERFORMANCE_TIMING", False)
PUBLIC_PERFORMANCE_LOGGING = env_bool("PUBLIC_PERFORMANCE_LOGGING", False)
PUBLIC_PERFORMANCE_DB_DIAGNOSTICS = env_bool("PUBLIC_PERFORMANCE_DB_DIAGNOSTICS", False)
PUBLIC_PERFORMANCE_BROWSER_DEBUG = DEBUG and env_bool("PUBLIC_PERFORMANCE_BROWSER_DEBUG", False)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"safe_context": {"()": "apps.core.observability.SensitiveDataFilter"}},
    "formatters": {
        "production": {"format": "%(asctime)s %(levelname)s %(name)s request_id=%(request_id)s %(message)s"},
        "public_performance": {"format": "%(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "filters": ["safe_context"], "formatter": "production"},
        "public_performance": {"class": "logging.StreamHandler", "formatter": "public_performance"},
    },
    "loggers": {
        "lumispixel.public_performance": {"handlers": ["public_performance"], "level": "INFO", "propagate": False},
    },
    "root": {"handlers": ["console"], "level": os.getenv("DJANGO_LOG_LEVEL", "INFO")},
}

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_SECURE_HSTS_SECONDS", "3600"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"

# Comma-separated Fernet keys, newest first. No fallback to Django SECRET_KEY.
EMAIL_PAYLOAD_KEYS = os.getenv('EMAIL_PAYLOAD_KEYS', '')

# Enable business email reconciliation only after verified outbox cutover.
EMAIL_RECONCILIATION_START = os.getenv("EMAIL_RECONCILIATION_START", "")
ASSIGNMENT_RECONCILIATION_ENABLED = env_bool("ASSIGNMENT_RECONCILIATION_ENABLED", False)
ASSIGNMENT_RECONCILIATION_START = os.getenv("ASSIGNMENT_RECONCILIATION_START", "")
if ASSIGNMENT_RECONCILIATION_ENABLED:
    from datetime import datetime as _datetime, timezone as _utc
    try:
        _assignment_cutover = _datetime.fromisoformat(ASSIGNMENT_RECONCILIATION_START)
    except ValueError:
        raise RuntimeError("Enabled assignment reconciliation requires an aware cutover timestamp.") from None
    if _assignment_cutover.tzinfo is None or _assignment_cutover > _datetime.now(_utc.utc):
        raise RuntimeError("Assignment reconciliation cutover must be timezone-aware and not in the future.")

# Opt-in after legal/operational retention approval; zero disables general payload purge.
EMAIL_TERMINAL_PAYLOAD_RETENTION_DAYS = int(os.getenv("EMAIL_TERMINAL_PAYLOAD_RETENTION_DAYS", "0"))

BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
EMAIL_DEV_LIVE_ENABLED = env_bool("EMAIL_DEV_LIVE_ENABLED", False)
EMAIL_DEV_RECIPIENT_ALLOWLIST = tuple(v.strip().casefold() for v in os.getenv("EMAIL_DEV_RECIPIENT_ALLOWLIST", "").split(",") if v.strip())
# Explicit production opt-in is required for unrestricted Brevo delivery.
EMAIL_BREVO_PRODUCTION_ENABLED = env_bool("EMAIL_BREVO_PRODUCTION_ENABLED", False)

# Fail closed before serving production traffic or starting background workers.
# Tests and local development remain isolated by their own settings module.
if EMAIL_TERMINAL_PAYLOAD_RETENTION_DAYS < 0:
    raise RuntimeError("EMAIL_TERMINAL_PAYLOAD_RETENTION_DAYS must be nonnegative.")
if EMAIL_RECONCILIATION_START:
    from datetime import datetime, timezone as datetime_timezone
    try:
        cutoff = datetime.fromisoformat(EMAIL_RECONCILIATION_START)
        if cutoff.tzinfo is None or cutoff.utcoffset() is None or cutoff > datetime.now(datetime_timezone.utc):
            raise ValueError
    except (TypeError, ValueError):
        raise RuntimeError("EMAIL_RECONCILIATION_START must be an aware, nonfuture ISO timestamp.") from None
if not DEBUG:
    from cryptography.fernet import Fernet, MultiFernet
    try:
        MultiFernet([Fernet(key.strip().encode("ascii")) for key in EMAIL_PAYLOAD_KEYS.split(",") if key.strip()])
    except (ValueError, TypeError, UnicodeError):
        raise RuntimeError("Production EMAIL_PAYLOAD_KEYS must contain valid Fernet keys.") from None
    if TRANSACTIONAL_EMAIL_TRANSPORT not in {"smtp", "brevo"}:
        raise RuntimeError("Unsupported production transactional email transport.")
    if EMAIL_DEV_LIVE_ENABLED:
        raise RuntimeError("Development live email mode is not permitted in production.")
    if TRANSACTIONAL_EMAIL_TRANSPORT == "brevo" and not (
        EMAIL_BREVO_PRODUCTION_ENABLED and BREVO_API_KEY.strip() and BREVO_WEBHOOK_TOKEN.strip()
    ):
        raise RuntimeError("Production Brevo requires explicit enablement, API credentials and webhook authentication.")

# IW6.10: enable only after lifecycle and deployment acceptance.
IW610_LIFECYCLE_ENABLED = env_bool("IW610_LIFECYCLE_ENABLED", False)

# Internal note writes require approved retention and access policy.
IW612_NOTES_WRITE_ENABLED = env_bool("IW612_NOTES_WRITE_ENABLED", False)

# IW9 reconciliation only: bounded statement-local work memory, not global tuning.
# 0 preserves the existing database setting. Higher candidates require acceptance.
IW9_LEDGER_WORK_MEM_MB = int(os.getenv("IW9_LEDGER_WORK_MEM_MB", "16"))
if IW9_LEDGER_WORK_MEM_MB not in (0, 4, 16, 32, 64):
    raise ValueError("IW9_LEDGER_WORK_MEM_MB must be 0, 4, 16, 32 or 64.")

# IW13 observation capture is opt-in until deployment/retention acceptance.
IW13_SECURITY_OBSERVATIONS_ENABLED = env_bool("IW13_SECURITY_OBSERVATIONS_ENABLED", False)

# IW14 Batch A: isolated tests only; no production override, producer or schedule.
IW14_EVENT_CAPTURE_ENABLED = False
IW14_EVENT_PROCESSING_ENABLED = False

# Full governance only on the verified local development profile. Never import the gallery UAT profile here.
_gallery_profile = dict(
    env=os.environ, debug=DEBUG, database=DATABASES["default"],
    environment=GALLERY_STORAGE_ENVIRONMENT, storage=GALLERY_STORAGE_BACKEND,
    uploads=USER_UPLOAD_STORAGE_BACKEND,
)
GALLERY_LOCAL_BLOCKERS = local_blockers(**_gallery_profile)
globals().update(gallery_flags(**_gallery_profile))
del _gallery_profile

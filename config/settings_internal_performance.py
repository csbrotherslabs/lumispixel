"""Explicit IP1 synthetic diagnostics profile; never deploy this settings module.

Use only against a disposable, synthetic development database and media.
The ordinary settings, authentication policy and cache boundary are unchanged.
"""
import os as _os
from copy import deepcopy as _deepcopy
from .ip1_targets import validate_targets as _validate_targets

from .settings import *  # noqa: F403,F401

IP1_TARGET_MODE = _validate_targets(globals(), _os.environ)

# Isolated experiment only. Production and ordinary dev settings keep their
# original connection policy; PgBouncer transaction safety switches remain.
from .ip1_targets import pool_connection_age as _pool_connection_age
_ip1_pool_age = _pool_connection_age(globals(), _os.environ)
if _ip1_pool_age is not None:
    DATABASES = _deepcopy(DATABASES)
    DATABASES["default"]["CONN_MAX_AGE"] = _ip1_pool_age

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
PUBLIC_PERFORMANCE_TIMING = False
PUBLIC_PERFORMANCE_LOGGING = False
PUBLIC_PERFORMANCE_DB_DIAGNOSTICS = False
PUBLIC_PERFORMANCE_BROWSER_DEBUG = False

# Do not deliver real emails or enqueue work on a shared broker during IP1.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
TRANSACTIONAL_EMAIL_TRANSPORT = "smtp"
BREVO_API_KEY = ""
EMAIL_DEV_LIVE_ENABLED = False
EMAIL_BREVO_PRODUCTION_ENABLED = False
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
VISUAL_SEARCH_DATABASE_URL = ""

MIDDLEWARE = [  # noqa: F405
    "apps.core.internal_performance.InternalPerformanceMiddleware",
    *[
        "apps.core.internal_performance.ProfiledAuthenticationMiddleware"
        if name == "django.contrib.auth.middleware.AuthenticationMiddleware" else name
        for name in MIDDLEWARE  # noqa: F405
    ],
    "apps.core.internal_performance.ViewBoundaryMiddleware",
]
TEMPLATES = _deepcopy(TEMPLATES)  # noqa: F405
for _backend in TEMPLATES:
    if _backend["BACKEND"] == "django.template.backends.django.DjangoTemplates":
        _backend.setdefault("NAME", "django")
        _backend["BACKEND"] = "apps.core.internal_performance.ProfiledDjangoTemplates"

LOGGING = _deepcopy(LOGGING)  # noqa: F405
LOGGING["handlers"]["internal_performance"] = {
    "class": "logging.StreamHandler", "formatter": "public_performance",
}
LOGGING["handlers"]["ip1_discard"] = {"class": "logging.NullHandler"}
LOGGING["loggers"]["lumispixel.internal_performance"] = {
    "handlers": ["internal_performance"], "level": "INFO", "propagate": False,
}
# The development server's ordinary request/SQL logs may include raw paths
# or query values; discard these in the dedicated synthetic profile only.
for _logger in ("django.server", "django.request", "django.db.backends"):
    LOGGING["loggers"][_logger] = {
        "handlers": ["ip1_discard"], "propagate": False, "level": "DEBUG",
    }

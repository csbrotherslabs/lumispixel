"""Explicit local Linux PostgreSQL/Gunicorn qualification; never staging."""
import os
from unittest.mock import patch

from django.conf import settings
from django.core.handlers.wsgi import WSGIHandler
from django.db import connection, connections
from django.test import TransactionTestCase, override_settings

from .iw3_fixtures import assert_test_database
from .iw17_capacity_acceptance import CapacityWorkload, emit
from .iw18_gunicorn_local import THREADS, WORKERS, local_gunicorn


def application():
    assert_test_database()
    # Child processes only. Representative finite connection reuse, not a
    # deployment configuration change; parent test connection lifecycle unchanged.
    connection.settings_dict["CONN_MAX_AGE"] = 60
    return WSGIHandler()


@override_settings(SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["127.0.0.1"],
                   MIDDLEWARE=["apps.internal_ops.iw17_attribution.IsolatedTimingMiddleware",
                               *settings.MIDDLEWARE])
class MultiprocessCapacityAcceptance(CapacityWorkload, TransactionTestCase):
    def test_linux_gunicorn_workload(self):
        self.assertEqual(os.environ.get("IW18_LOCAL_MULTIPROCESS"), "1")
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        self.assertFalse(connection.in_atomic_block)
        self.assertEqual(settings.CELERY_BROKER_URL, "memory://")
        self.assertEqual(settings.CELERY_RESULT_BACKEND, "cache+memory://")
        self.assertEqual(settings.USER_UPLOAD_STORAGE_BACKEND, "local")
        self.assertEqual(settings.EMAIL_BACKEND, "django.core.mail.backends.locmem.EmailBackend")
        self.assertFalse(settings.AUTH_LOGIN_THROTTLE_REDIS_ENABLED)
        connections.close_all()
        with patch.dict(os.environ, {"IW17_CAPACITY_PROFILE": "iw18_multiprocess"}):
            with local_gunicorn(application) as origin:
                emit("IW18_GUNICORN_TOPOLOGY", {"workers": WORKERS, "threads": THREADS,
                     "worker_class": "gthread", "connection_max_age_seconds": 60,
                     "environment": "isolated_local_test", "workers_ready": WORKERS})
                self.run_bounded_mixed_workload(origin, multiprocess=True)

import contextlib
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import start_dev as dev


def configuration():
    values = dict(
        DJANGO_SETTINGS_MODULE="config.settings_test", DJANGO_PUBLIC_BASE_URL=dev.ORIGIN,
        GALLERY_STORAGE_BACKEND="b2", GALLERY_STORAGE_ENVIRONMENT="dev",
        USER_UPLOAD_STORAGE_BACKEND="b2", B2_BUCKET_NAME=dev.BUCKET,
        B2_REGION="us-east-005", B2_ENDPOINT_URL=dev.ENDPOINT,
        B2_SITE_BUCKET_NAME="lumispixel-dev-site-media",
        B2_PRIVATE_UPLOAD_BUCKET_NAME="lumispixel-dev-private-media",
        MEDIA_DELIVERY_BASE_URL="http://127.0.0.1:8787",
        SITE_MEDIA_DELIVERY_BASE_URL="https://site-media-dev.lumispixel.com",
        CELERY_BROKER_URL="redis://127.0.0.1:6379/0", CELERY_RESULT_BACKEND="redis://127.0.0.1:6379/1",
        DATABASE_URL="postgresql://dev/lumispixel_dev",
        DB_POOL_URL="postgresql://dev/lumispixel-dev-pool", MEDIA_SIGNING_SECRET="x"*32,
        DJANGO_DEBUG="1", SOCIAL_PREVIEWS_ENABLED="True", SOCIAL_PHOTO_EXPORTS_ENABLED="True",
        DB_SSL_REQUIRE="1", DB_TRANSACTION_POOLING="1", DJANGO_SECRET_KEY="canary")
    for prefix in ["B2_", "B2_SITE_", "B2_PRIVATE_UPLOAD_"]:
        values[prefix+"ACCESS_KEY_ID"] = "app"
        values[prefix+"SECRET_ACCESS_KEY"] = "canary"
    return values


class LauncherTests(unittest.TestCase):
    def test_configuration_wins_without_logging_values(self):
        old = {"DJANGO_SETTINGS_MODULE": "config.settings_test", "GALLERY_STORAGE_BACKEND": "local",
               "CELERY_BROKER_URL": "memory://", "B2_SECRET_ACCESS_KEY": "old-secret"}
        with contextlib.redirect_stdout(io.StringIO()) as log:
            env = dev.configure(configuration(), old)
        self.assertEqual(env["DJANGO_SETTINGS_MODULE"], "config.settings")
        self.assertEqual(env["GALLERY_STORAGE_BACKEND"], "b2")
        self.assertEqual(old["GALLERY_STORAGE_BACKEND"], "local")
        self.assertIn("CELERY_BROKER_URL", log.getvalue())
        self.assertNotIn("canary", log.getvalue())
        self.assertNotIn("old-secret", log.getvalue())

    def test_rejects_unsafe_targets(self):
        for key, bad in dict(DJANGO_DEBUG="0", DATABASE_URL="postgresql://db/lumispixel",
                             DB_POOL_URL="postgresql://db/prod", B2_SITE_BUCKET_NAME="production",
                             GALLERY_STORAGE_ENVIRONMENT="prod", CELERY_BROKER_URL="memory://",
                             CELERY_RESULT_BACKEND="redis://remote/1", MEDIA_SIGNING_SECRET="",
                             DJANGO_PUBLIC_BASE_URL="http://127.0.0.1:8792").items():
            with self.subTest(key=key), self.assertRaises(dev.Stop):
                dev.configure({**configuration(), key: bad}, {})

    def test_worker_is_local_and_separate(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(dev, "ROOT", Path(tmp)), \
                patch.object(dev.shutil, "which", return_value="node"), \
                patch.dict(os.environ, DJANGO_SECRET_KEY="canary"):
            folder = Path(tmp) / "cloudflare/media-worker"
            cli = folder / "node_modules/wrangler/bin/wrangler.js"
            cli.parent.mkdir(parents=True)
            cli.touch()
            bindings = dict(B2_BUCKET_NAME=dev.BUCKET, B2_REGION="us-east-005",
                            B2_ENDPOINT_URL=dev.ENDPOINT, B2_ALLOWED_PREFIX="private/dev/")
            (folder / "wrangler.jsonc").write_text(json.dumps({"vars": bindings}))
            secrets = dict(B2_ACCESS_KEY_ID="worker", B2_SECRET_ACCESS_KEY="other", MEDIA_SIGNING_SECRET="x"*32)
            with patch.object(dev, "read_env", return_value=secrets):
                cmd, cwd, env = dev.worker_plan(configuration())
                self.assertIn("--local", cmd)
                self.assertEqual(cwd, folder)
                self.assertNotIn("DJANGO_SECRET_KEY", env)
                for key, bad in (("B2_ALLOWED_PREFIX", "private/prod/"), ("MEDIA_SIGNING_SECRET", "wrong"),
                                 ("B2_ACCESS_KEY_ID", "app")):
                    with patch.dict(secrets, {key: bad}), self.assertRaises(dev.Stop):
                        dev.worker_plan(configuration())

    def test_external_listener_left_running(self):
        with socket.socket() as sock:
            sock.bind((dev.HOST, 0))
            sock.listen()
            port = sock.getsockname()[1]
            with self.assertRaises(dev.Stop):
                dev.available(port)
            self.assertTrue(dev.listening(port))

    def test_partial_stack_cleanup(self):
        stack = dev.Stack()
        try:
            stack.start("fixture", [sys.executable, "-c", "import time; time.sleep(45)"])
            first = stack.children[0][1]
            with self.assertRaises(dev.Stop):
                stack.start("broken", [sys.executable, "-c", "raise SystemExit(2)"], ready=lambda: False)
        finally:
            stack.close()
        self.assertIsNotNone(first.poll())

    def test_windows_shutdown_order(self):
        stack = dev.Stack()
        a, b = MagicMock(), MagicMock()
        a.poll.return_value = b.poll.return_value = None
        stack.children = [("worker", a), ("beat", b)]
        sequence = []
        a.send_signal.side_effect = lambda sig: sequence.append("worker")
        b.send_signal.side_effect = lambda sig: sequence.append("beat")
        with patch.object(dev, "WINDOWS", True), patch.object(dev.signal, "CTRL_BREAK_EVENT", 1, create=True):
            stack.close()
        self.assertEqual(sequence, ["beat", "worker"])

    def test_preflight_checks_live_pool_and_redis(self):
        values = configuration()
        settings = MagicMock(DEBUG=True, GALLERY_STORAGE_BACKEND="b2", GALLERY_STORAGE_ENVIRONMENT="dev",
                             PUBLIC_BASE_URL=dev.ORIGIN, SOCIAL_PREVIEWS_ENABLED=True,
                             SOCIAL_PHOTO_EXPORTS_ENABLED=True, SS1_SITE_FIXTURE=False,
                             CELERY_TASK_DEFAULT_QUEUE="celery", CELERY_TASK_ROUTES={
                                 "preview": {"queue": "media"}, "jobs": {"queue": "automation"}})
        conn = MagicMock(vendor="postgresql", settings_dict={"NAME": "lumispixel-dev-pool"})
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = ("lumispixel_dev",)
        app = MagicMock()
        app.conf.broker_url = values["CELERY_BROKER_URL"]
        app.conf.result_backend = values["CELERY_RESULT_BACKEND"]
        redis = MagicMock()
        modules = {"django": MagicMock(), "django.conf": MagicMock(settings=settings),
                   "django.db": MagicMock(connection=conn), "config.celery": MagicMock(app=app),
                   "redis": redis}
        with patch.dict(sys.modules, modules), patch.dict(os.environ, values):
            self.assertEqual(dev.preflight()[1], "automation,celery,media")
            self.assertEqual(redis.Redis.from_url.call_count, 2)
            cursor.fetchone.return_value = ("lumispixel",)
            with self.assertRaises(dev.Stop):
                dev.preflight()
            self.assertEqual(redis.Redis.from_url.call_count, 2)

from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, connection
from django.test import SimpleTestCase, TransactionTestCase

from .ss1_stage import HEALTH, LOCAL, Selection, gateway, read_only, validate_dev, verify


def invoke(app, path, host=LOCAL, method="GET", **extra):
    environ = {"HTTP_HOST": host, "PATH_INFO": path, "REQUEST_METHOD": method, **extra}
    response = []
    body = b"".join(app(environ, lambda status, headers: response.extend((status, dict(headers)))))
    return int(response[0][:3]), response[1], body


class StageTests(SimpleTestCase):
    def test_dev_only(self):
        db = dict(ENGINE="django.db.backends.postgresql", HOST="sample.db.ondigitalocean.com",
                  NAME="lumispixel-dev-pool", PORT="25061")
        profile = SimpleNamespace(DEBUG=True, DATABASES={"default": db},
                                  GALLERY_STORAGE_ENVIRONMENT="dev", GALLERY_STORAGE_BACKEND="b2",
                                  USER_UPLOAD_STORAGE_BACKEND="b2", B2_ENDPOINT_URL="https://example.invalid",
                                  B2_BUCKET_NAME="lumispixel-dev-gallery")
        validate_dev(profile)
        for key, value in (("DEBUG", False), ("GALLERY_STORAGE_ENVIRONMENT", "prod"),
                           ("B2_BUCKET_NAME", "lumispixel-prod-gallery"),
                           ("DATABASES", {"default": dict(db, NAME="other")})):
            with self.subTest(key=key), patch.object(profile, key, value), self.assertRaises(ValueError):
                validate_dev(profile)

    def test_locked(self):
        app = gateway()
        self.assertEqual(invoke(app, HEALTH)[2], b"SS1 locked")
        self.assertEqual(invoke(app, HEALTH, method="HEAD")[2], b"")
        self.assertEqual(invoke(app, HEALTH, host="unknown.example")[0], 404)
        for path in ("/", "/admin/", "/media/", "/photographer/workspace/", "/galleries/access/test/"):
            self.assertEqual(invoke(app, path)[0], 404)

    def test_public_mode_requires_exact_origin_and_selection(self):
        with self.assertRaises(ValueError):
            gateway(origin="https://demo.trycloudflare.com")
        for origin in ("http://demo.trycloudflare.com", "https://demo.trycloudflare.com.example",
                       "https://lumispixel.com", "https://demo.trycloudflare.com/path"):
            with self.assertRaises(ValueError):
                gateway(Selection(uuid4(), uuid4()), origin)

    def test_reject_before_database(self):
        item = Selection(uuid4(), uuid4())
        host = "ss1-fixture.trycloudflare.com"
        app = gateway(item, "https://" + host)
        with patch("apps.social_previews.ss1_stage.content") as read:
            for path in (HEALTH, Selection(uuid4(), item.version).path, Selection(item.gallery, uuid4()).cover,
                         item.path + "photos/1/owner/share-photo/", item.path + "../admin/"):
                self.assertEqual(invoke(app, path, host)[0], 404)
            for extra in (dict(method="POST"), dict(QUERY_STRING="token=abc"), dict(CONTENT_LENGTH="1")):
                self.assertEqual(invoke(app, item.path, host, **extra)[0], 404)
            self.assertEqual(invoke(app, item.path, HTTP_X_FORWARDED_HOST=host)[0], 404)
            read.assert_not_called()

    def test_generic_errors(self):
        item = Selection(uuid4(), uuid4())
        with patch("apps.social_previews.ss1_stage.content", side_effect=RuntimeError("sensitive")):
            status, headers, body = invoke(gateway(item), item.path)
        self.assertEqual(status, 503)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertNotIn(b"sensitive", body)


@skipUnless(connection.vendor == "postgresql", "SS1 staging uses PostgreSQL")
class StageTransactionTests(TransactionTestCase):
    def test_pool_read_only_and_reset(self):
        from .models import Preview

        verify(None)
        with self.assertRaises(DatabaseError) as failure:
            with read_only():
                Preview.objects.create(gallery_uuid=uuid4(), namespace="fixture", revision="fixture")
        cause = failure.exception.__cause__
        self.assertEqual(getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None), "25006")
        self.assertFalse(Preview.objects.exists())
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            self.assertEqual(cursor.fetchone(), ("off",))

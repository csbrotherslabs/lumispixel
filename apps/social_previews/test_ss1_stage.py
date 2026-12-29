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
    def profile(self):
        db = dict(ENGINE="django.db.backends.postgresql", HOST="sample.db.ondigitalocean.com",
                  NAME="lumispixel-dev-pool", PORT="25061")
        profile = SimpleNamespace(DEBUG=True, DATABASES={"default": db},
                                  GALLERY_STORAGE_ENVIRONMENT="dev", GALLERY_STORAGE_BACKEND="b2",
                                  USER_UPLOAD_STORAGE_BACKEND="b2", B2_ENDPOINT_URL="https://example.invalid",
                                  B2_BUCKET_NAME="lumispixel-dev-gallery")
        return profile

    def test_dev_only(self):
        profile = self.profile()
        db = profile.DATABASES["default"]
        validate_dev(profile)
        for key, value in (("DEBUG", False), ("GALLERY_STORAGE_ENVIRONMENT", "prod"),
                           ("B2_BUCKET_NAME", "lumispixel-prod-gallery"),
                           ("DATABASES", {"default": dict(db, NAME="other")})):
            with self.subTest(key=key), patch.object(profile, key, value), self.assertRaises(ValueError):
                validate_dev(profile)

    def test_diagnostics_identify_only_failed_criteria(self):
        profile = self.profile()
        profile.B2_BUCKET_NAME = "private-production-name"
        profile.B2_ENDPOINT_URL = "http://secret.invalid"
        with self.assertRaises(ValueError) as error:
            validate_dev(profile)
        message = str(error.exception)
        self.assertIn("B2_BUCKET_NAME", message)
        self.assertIn("B2_ENDPOINT_URL", message)
        self.assertNotIn("private-production-name", message)
        self.assertNotIn("secret.invalid", message)
        self.assertNotIn("PostgreSQL", message)

    def test_operator_requires_distinct_development_storage(self):
        from .ss1_prepare import validate_storage

        profile = self.profile()
        profile.B2_SITE_BUCKET_NAME = "lumispixel-dev-site"
        profile.B2_PRIVATE_UPLOAD_BUCKET_NAME = "lumispixel-dev-private"
        validate_storage(profile)
        for bucket in ("unclassified", "lumispixel-prod-dev", profile.B2_SITE_BUCKET_NAME):
            profile.B2_BUCKET_NAME = bucket
            with self.assertRaises(ValueError):
                validate_storage(profile)

    def test_session_is_child_only_and_requires_dev_key(self):
        from .ss1_prepare import session_environment

        parent = {"B2_BUCKET_NAME": "previous", "B2_ACCESS_KEY_ID": "previous-key",
                  "DATABASE_URL": "same-dev-database"}
        child = session_environment(parent, "lumispixel-dev-gallery", "test-key", "test-secret")
        self.assertEqual(parent["B2_BUCKET_NAME"], "previous")
        self.assertNotIn("B2_SECRET_ACCESS_KEY", parent)
        self.assertEqual(child["DATABASE_URL"], parent["DATABASE_URL"])
        self.assertEqual(child["B2_ACCESS_KEY_ID"], "test-key")
        self.assertEqual(child["SOCIAL_PREVIEWS_ENABLED"], "False")
        self.assertEqual(child["CELERY_BROKER_URL"], "memory://")
        for bucket, secret in (("production-dev", "key"), ("unclassified", "key"), ("gallery-dev", "")):
            with self.assertRaises(ValueError):
                session_environment(parent, bucket, "test-key", secret)

    def test_reserved_buckets_rejected_before_credentials(self):
        from .ss1_prepare import prompt_bucket

        profile = SimpleNamespace(B2_REGION="example", B2_SITE_BUCKET_NAME="lumispixel-dev-site-media",
                                  B2_PRIVATE_UPLOAD_BUCKET_NAME="lumispixel-dev-private-media")
        for name, role in ((profile.B2_SITE_BUCKET_NAME, "site media"),
                           (profile.B2_PRIVATE_UPLOAD_BUCKET_NAME, "private uploads")):
            with patch("builtins.input", return_value=name), patch("builtins.print"), \
                    self.assertRaisesRegex(ValueError, role):
                prompt_bucket(profile)
        with patch("builtins.input", return_value="lumispixel-dev-gallery"), patch("builtins.print"):
            self.assertEqual(prompt_bucket(profile), "lumispixel-dev-gallery")

    def test_site_session_has_no_gallery_credentials(self):
        from .ss1_prepare import site_environment, validate_storage

        parent = {"B2_BUCKET_NAME": "prod", "B2_ACCESS_KEY_ID": "old", "B2_SECRET_ACCESS_KEY": "old"}
        env = site_environment(parent)
        self.assertEqual(env["SS1_SITE_FIXTURE"], "1")
        self.assertEqual(parent["B2_BUCKET_NAME"], "prod")
        profile = self.profile()
        for field in parent:
            self.assertEqual(env[field], "")
            setattr(profile, field, env[field])
        profile.SS1_SITE_FIXTURE = True
        profile.GALLERY_STORAGE_BACKEND = env["GALLERY_STORAGE_BACKEND"]
        profile.B2_SITE_BUCKET_NAME = "lumispixel-dev-site-media"
        profile.B2_PRIVATE_UPLOAD_BUCKET_NAME = "lumispixel-dev-private-media"
        validate_storage(profile)
        for name, value in (("B2_SITE_BUCKET_NAME", "lumispixel-prod-site-media"),
                            ("GALLERY_STORAGE_ENVIRONMENT", "prod"), ("B2_BUCKET_NAME", "dev-gallery"),
                            ("B2_ACCESS_KEY_ID", "old"), ("B2_PRIVATE_UPLOAD_BUCKET_NAME", profile.B2_SITE_BUCKET_NAME)):
            with patch.object(profile, name, value), self.assertRaises(ValueError):
                validate_storage(profile)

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
            for path in (HEALTH, Selection(uuid4(), item.version).short_path, Selection(uuid4(), item.version).path, Selection(item.gallery, uuid4()).cover,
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


class SiteWorkspaceCardTests(SimpleTestCase):
    def setUp(self):
        import os

        self.enterContext(patch.dict(os.environ, {"SS1_SITE_FIXTURE": "1"}))
        self.enterContext(self.settings(
            DEBUG=True, GALLERY_STORAGE_BACKEND="local", GALLERY_STORAGE_ENVIRONMENT="dev",
            USER_UPLOAD_STORAGE_BACKEND="b2", B2_SITE_BUCKET_NAME="lumispixel-dev-site-media",
            MEDIA_DELIVERY_BASE_URL="https://media-dev.lumispixel.com", MEDIA_SIGNING_SECRET="test", MEDIA_SIGNED_URL_TTL=300,
        ))
        from apps.galleries.media_delivery import signed_media_url
        self.url = signed_media_url("galleries/1/2/test.jpg", variant="card")
        self.gallery = SimpleNamespace(name="Existing", cover_image=None)

    def test_existing_photo_card(self):
        from .ss1_cards import workspace_card

        response = workspace_card(self.gallery, SimpleNamespace(card_thumbnail_url=self.url))
        self.assertEqual(response.url, self.url)
        self.assertIn("no-store", response["Cache-Control"])

    def test_existing_cover_uses_thumbnail(self):
        from .ss1_cards import workspace_card

        self.gallery.cover_image = True
        from apps.galleries.media_delivery import signed_media_url
        self.gallery.cover_mobile_url = signed_media_url("galleries/covers-v2/2/originals/test.jpg", variant="thumbnail")
        self.assertEqual(workspace_card(self.gallery).url, self.gallery.cover_mobile_url)

    def test_other_origins_and_production_blocked(self):
        from django.http import Http404
        from .ss1_cards import workspace_card

        with self.assertRaises(Http404):
            workspace_card(self.gallery, SimpleNamespace(card_thumbnail_url="https://example.org/private/dev/x"))
        for override in ({"DEBUG": False}, {"GALLERY_STORAGE_ENVIRONMENT": "prod"},
                         {"MEDIA_DELIVERY_BASE_URL": "https://media.lumispixel.com"}):
            with self.settings(**override), self.assertRaises(Http404):
                workspace_card(self.gallery, SimpleNamespace(card_thumbnail_url=self.url))

    def test_fixture_stream_is_bounded_and_stripped(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from .ss1_cards import workspace_card
        from .ss1_stage import SITE_TITLE

        source = BytesIO()
        exif = Image.Exif()
        exif[270] = "private"
        Image.new("RGB", (2400, 1200)).save(source, "JPEG", exif=exif)
        upload = SimpleUploadedFile("test.jpg", source.getvalue())
        cover = SimpleNamespace(name="galleries/covers/test.jpg", open=upload.open)
        response = workspace_card(SimpleNamespace(name=SITE_TITLE, cover_image=cover))
        with Image.open(BytesIO(b"".join(response.streaming_content))) as result:
            self.assertEqual(result.size, (960, 480))
            self.assertEqual(result.format, "WEBP")
            self.assertFalse(result.getexif())
        response.close()

    def test_existing_private_cover_without_delivery_service(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from .ss1_cards import workspace_card

        source = BytesIO()
        Image.new("RGB", (1400, 700)).save(source, "JPEG")
        upload = SimpleUploadedFile("cover.jpg", source.getvalue())
        self.gallery.cover_image = SimpleNamespace(name="galleries/covers/old.jpg", open=upload.open)
        with self.settings(MEDIA_SIGNING_SECRET=""):
            response = workspace_card(self.gallery)
        self.assertEqual(response.status_code, 200)
        self.assertIn("private", response["Cache-Control"])
        with Image.open(BytesIO(b"".join(response.streaming_content))) as image:
            self.assertEqual(image.size, (960, 480))
        response.close()

    def test_loopback_card_uses_exact_configured_origin_and_variant(self):
        from django.http import Http404
        from apps.galleries.media_delivery import signed_media_url
        from .ss1_cards import workspace_card

        with self.settings(MEDIA_DELIVERY_BASE_URL="http://127.0.0.1:8787"):
            url = signed_media_url("galleries/1/2/test.jpg", variant="card")
            response = workspace_card(self.gallery, SimpleNamespace(card_thumbnail_url=url))
            self.assertEqual(response.url, url)
            for bad in (url.replace("8787", "9000", 1), url.replace("/dev/", "/prod/"),
                        url.replace("variant=card", "variant=original"), url.split("?")[0]):
                with self.assertRaises(Http404):
                    workspace_card(self.gallery, SimpleNamespace(card_thumbnail_url=bad))

    def test_loopback_lookalikes_rejected(self):
        from .ss1_cards import delivery_origin

        for origin in ("http://127.0.0.1:8791", "http://127.0.0.1.example.org:8787", "http://127.0.0.1:8787@evil.example",
                       "http://127.0.0.1:8787/path", "http://127.0.0.1:65536"):
            with self.settings(MEDIA_DELIVERY_BASE_URL=origin):
                self.assertFalse(delivery_origin())


class PrepareCommandTests(SimpleTestCase):
    def run_prepare(self, profile):
        from . import ss1_prepare, ss1_stage

        profile.configured = False
        profile.STORAGES = {}
        key = uuid4()
        with (
            patch.object(ss1_stage, "settings", profile),
            patch.object(ss1_prepare, "settings", profile),
            patch.object(ss1_stage, "load_profile"),
            patch("django.setup"),
            patch.object(ss1_prepare, "verify") as verify_db,
            patch("sys.argv", ["ss1_prepare", "--prepare", str(key)]),
            patch("builtins.input", return_value="SS1 Sunset Test"),
            patch.object(ss1_prepare, "prepare") as generate,
        ):
            ss1_prepare.main()
            verify_db.assert_called_once_with(None)
            generate.assert_called_once_with(key, "SS1 Sunset Test")
            self.assertFalse(profile.DEBUG)
            self.assertTrue(profile.SOCIAL_PREVIEWS_ENABLED)
            self.assertFalse(profile.SOCIAL_PHOTO_EXPORTS_ENABLED)

    def test_site_prepare_accepts_dev_source_then_disables_debug(self):
        from .ss1_stage import SITE_BUCKET

        profile = StageTests().profile()
        profile.SS1_SITE_FIXTURE = True
        profile.GALLERY_STORAGE_BACKEND = "local"
        profile.B2_ACCESS_KEY_ID = profile.B2_SECRET_ACCESS_KEY = profile.B2_BUCKET_NAME = ""
        profile.B2_SITE_BUCKET_NAME = SITE_BUCKET
        profile.B2_PRIVATE_UPLOAD_BUCKET_NAME = "lumispixel-dev-private"
        self.run_prepare(profile)

    def test_private_prepare_validates_source_and_bucket_separation_before_setup(self):
        from .ss1_stage import configure

        profile = StageTests().profile()
        profile.configured = False
        profile.B2_SITE_BUCKET_NAME = "lumispixel-dev-site"
        profile.B2_PRIVATE_UPLOAD_BUCKET_NAME = "lumispixel-dev-private"
        for key, value in (("DEBUG", False), ("B2_BUCKET_NAME", profile.B2_SITE_BUCKET_NAME)):
            with (
                patch("apps.social_previews.ss1_stage.settings", profile),
                patch("apps.social_previews.ss1_stage.load_profile"),
                patch.object(profile, key, value),
                patch("django.setup") as setup,
            ):
                with self.assertRaises(ValueError):
                    configure(None, None, prepare=True)
                setup.assert_not_called()
        self.run_prepare(profile)


class DeviceGatewayTests(SimpleTestCase):
    def test_device_session_is_pinned_and_expires(self):
        from .ss1_device import DATA, PAGE, SUNSET, device_gateway

        item = Selection(SUNSET, uuid4())
        host = "private-test.trycloudflare.com"
        token = "z" * 43
        with self.assertRaises(ValueError):
            device_gateway(Selection(uuid4(), uuid4()), None, token)
        with patch("apps.social_previews.ss1_device.monotonic", return_value=10) as clock, \
                patch("apps.social_previews.ss1_device.payload", return_value=b"card") as read:
            app = device_gateway(item, "https://" + host, token)
            status, headers, body = invoke(app, PAGE, host)
            self.assertEqual(status, 200)
            self.assertIn("no-store", headers["Cache-Control"])
            self.assertNotIn(token.encode(), body)
            self.assertNotIn(str(SUNSET).encode(), body)
            self.assertNotIn(b'data-mode="photo"', body)
            for path in (DATA, HEALTH, "/admin/", "/photographer/", "/static/js/social_cards.js", "/"):
                self.assertEqual(invoke(app, path, host)[0], 404)
            for extra in (dict(HTTP_X_SS1_DEVICE="bad"), dict(QUERY_STRING="x=1"),
                          dict(method="POST"), dict(CONTENT_LENGTH="2"), dict(HTTP_TRANSFER_ENCODING="chunked")):
                args = {"HTTP_X_SS1_DEVICE": token, **extra}
                self.assertEqual(invoke(app, DATA, host, **args)[0], 404)
            self.assertEqual(invoke(app, DATA, LOCAL, HTTP_X_SS1_DEVICE=token)[0], 404)
            read.assert_not_called()
            self.assertEqual(invoke(app, DATA, host, HTTP_X_SS1_DEVICE=token)[0], 200)
            read.assert_called_once_with(item, None)
            clock.return_value = 911
            for path in (PAGE, DATA, item.cover, item.short_path):
                self.assertEqual(invoke(app, path, host, HTTP_X_SS1_DEVICE=token)[0], 404)
            self.assertEqual(read.call_count, 1)

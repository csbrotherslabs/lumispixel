from copy import deepcopy

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.ip1_targets import target_fingerprint, validate_targets


class IP1TargetTests(SimpleTestCase):
    def setUp(self):
        self.config = {
            "DEBUG": True,
            "DATABASES": {"default": {
                "ENGINE": "django.db.backends.postgresql", "HOST": "dev.example",
                "PORT": 25060, "NAME": "dev", "USER": "test", "PASSWORD": "secret",
            }},
            "DB_TRANSACTION_POOLING": True,
            "GALLERY_STORAGE_ENVIRONMENT": "dev",
            "GALLERY_STORAGE_BACKEND": "b2",
            "USER_UPLOAD_STORAGE_BACKEND": "local",
            "B2_BUCKET_NAME": "lumispixel-dev-galleries",
            "B2_ENDPOINT_URL": "https://s3.example",
            "MEDIA_DELIVERY_BASE_URL": "https://media-dev.lumispixel.com",
        }
        self.env = {"LUMISPIXEL_IP1_SYNTHETIC": "1", "LUMISPIXEL_IP1_REMOTE": "1",
                    "LUMISPIXEL_IP1_TARGET_SHA256": target_fingerprint(self.config)}

    def test_pinned_remote_target(self):
        self.assertEqual(validate_targets(self.config, self.env), "remote")

    def test_local_target_needs_no_remote_pin(self):
        self.config["DATABASES"]["default"]["HOST"] = "localhost"
        self.config["GALLERY_STORAGE_BACKEND"] = "local"
        self.assertEqual(validate_targets(self.config, {"LUMISPIXEL_IP1_SYNTHETIC": "1"}), "local")

    def test_opt_in_and_pin_required(self):
        for key in self.env:
            with self.subTest(key=key), self.assertRaises(ImproperlyConfigured):
                validate_targets(self.config, {k: v for k, v in self.env.items() if k != key})

    def test_changed_targets_rejected(self):
        for key in ("HOST", "PORT", "NAME", "USER"):
            with self.subTest(key=key):
                config = deepcopy(self.config)
                config["DATABASES"]["default"][key] = "different"
                with self.assertRaises(ImproperlyConfigured):
                    validate_targets(config, self.env)
        self.config["B2_BUCKET_NAME"] = "different-dev"
        with self.assertRaises(ImproperlyConfigured):
            validate_targets(self.config, self.env)

    def test_production_rejected_even_when_pinned(self):
        for key, value in (
            ("DEBUG", False), ("GALLERY_STORAGE_ENVIRONMENT", "prod"),
            ("B2_BUCKET_NAME", "lumispixel-prod-galleries"),
            ("MEDIA_DELIVERY_BASE_URL", "https://media.lumispixel.com"),
        ):
            with self.subTest(key=key):
                config = deepcopy(self.config)
                config[key] = value
                env = dict(self.env, LUMISPIXEL_IP1_TARGET_SHA256=target_fingerprint(config))
                with self.assertRaises(ImproperlyConfigured):
                    validate_targets(config, env)

    def test_fingerprint_excludes_password_and_access_keys(self):
        self.config["DATABASES"]["default"]["PASSWORD"] = "changed"
        self.config["B2_ACCESS_KEY_ID"] = "changed"
        self.config["B2_SECRET_ACCESS_KEY"] = "changed"
        self.assertEqual(target_fingerprint(self.config), self.env["LUMISPIXEL_IP1_TARGET_SHA256"])

    def test_known_shared_gallery_requires_explicit_verified_prefix(self):
        self.config["B2_BUCKET_NAME"] = "lumispixel-production-media"
        self.config["MEDIA_DELIVERY_BASE_URL"] = "http://127.0.0.1:8787"
        env = dict(self.env, LUMISPIXEL_IP1_TARGET_SHA256=target_fingerprint(self.config))
        with self.assertRaises(ImproperlyConfigured):
            validate_targets(self.config, env)
        env["LUMISPIXEL_IP1_SHARED_GALLERY_DEV_VERIFIED"] = "1"
        self.assertEqual(validate_targets(self.config, env), "remote")

    def test_shared_exception_is_narrow(self):
        for key, value in (
            ("B2_BUCKET_NAME", "another-production-media"),
            ("GALLERY_STORAGE_ENVIRONMENT", "prod"),
            ("MEDIA_DELIVERY_BASE_URL", "https://media.lumispixel.com"),
            ("MEDIA_DELIVERY_BASE_URL", "http://127.0.0.1:8788"),
            ("MEDIA_DELIVERY_BASE_URL", "http://127.0.0.1:8787/other"),
            ("B2_ENDPOINT_URL", "http://127.0.0.1:8787"),
        ):
            with self.subTest(key=key, value=value):
                config = deepcopy(self.config)
                config["B2_BUCKET_NAME"] = "lumispixel-production-media"
                config["MEDIA_DELIVERY_BASE_URL"] = "http://127.0.0.1:8787"
                config[key] = value
                env = dict(self.env, LUMISPIXEL_IP1_TARGET_SHA256=target_fingerprint(config),
                           LUMISPIXEL_IP1_SHARED_GALLERY_DEV_VERIFIED="1")
                with self.assertRaises(ImproperlyConfigured):
                    validate_targets(config, env)

    def test_shared_exception_never_applies_to_upload_buckets(self):
        self.config.update(
            B2_BUCKET_NAME="lumispixel-production-media",
            USER_UPLOAD_STORAGE_BACKEND="b2",
            B2_SITE_BUCKET_NAME="lumispixel-production-media",
            B2_PRIVATE_UPLOAD_BUCKET_NAME="lumispixel-dev-private-media",
            SITE_MEDIA_DELIVERY_BASE_URL="https://site-media-dev.lumispixel.com",
        )
        env = dict(self.env, LUMISPIXEL_IP1_TARGET_SHA256=target_fingerprint(self.config),
                   LUMISPIXEL_IP1_SHARED_GALLERY_DEV_VERIFIED="1")
        with self.assertRaises(ImproperlyConfigured):
            validate_targets(self.config, env)

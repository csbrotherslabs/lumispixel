"""Opt-in C.8 regression gate. No writes outside the isolated Django test database."""
import os
import runpy
from types import ModuleType
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.template import Context, Template
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from config.gallery_uat import local_flags, loopback_only, stage_flags
from .governance_acceptance import IntegratedFixtures
from .models import GalleryStorageDeletion


class ActivationPolicyTests(SimpleTestCase):
    local = dict(debug=True, environment="dev", storage="local", uploads="local",
                 database=dict(ENGINE="django.db.backends.postgresql", HOST="127.0.0.1",
                               NAME="lumispixel_local", OPTIONS={"application_name": "local"}))

    def test_only_known_stages_without_execution(self):
        for stage, enabled in (("off", 0), ("ownership", 1), ("review", 3)):
            flags = local_flags(stage, **self.local)
            self.assertEqual(sum(flags.values()), enabled)
            self.assertIs(flags["GALLERY_DELETION_EXECUTION_ENABLED"], False)
        for stage in ("execute", "true", "REVIEW", "", None):
            with self.assertRaises(ImproperlyConfigured):
                local_flags(stage, **self.local)

    def test_explicit_settings_profile_and_restart(self):
        base = ModuleType("config.settings")
        base.DEBUG = True
        base.DATABASES = {"default": self.local["database"]}
        base.GALLERY_STORAGE_ENVIRONMENT = "dev"
        base.GALLERY_STORAGE_BACKEND = base.USER_UPLOAD_STORAGE_BACKEND = "local"
        base.MIDDLEWARE, base.STORAGES = [], {}
        key = "LUMISPIXEL_GALLERY_UAT_STAGE"
        with patch.dict("sys.modules", {"config.settings": base}), patch.dict(os.environ, {}, clear=True):
            for stage in ("ownership", "review", None):
                if stage:
                    os.environ[key] = stage
                else:
                    del os.environ[key]
                profile = runpy.run_module("config.settings_gallery_uat")
                for name, expected in stage_flags(stage or "off").items():
                    self.assertIs(profile[name], expected)
                    self.assertFalse(hasattr(base, name))
                self.assertEqual(profile["MIDDLEWARE"][0], "config.gallery_uat.loopback_only")
                self.assertEqual(profile["CELERY_BROKER_URL"], "memory://")
            os.environ["PGSERVICE"] = "remote"
            with self.assertRaises(ImproperlyConfigured):
                runpy.run_module("config.settings_gallery_uat")

    def test_isolated_profile_replaces_pooled_database_and_b2(self):
        base = ModuleType("config.settings")
        base.DEBUG, base.GALLERY_STORAGE_ENVIRONMENT = True, "dev"
        base.GALLERY_STORAGE_BACKEND = base.USER_UPLOAD_STORAGE_BACKEND = "b2"
        base.DATABASES = {"default": {"HOST": "remote", "OPTIONS": {"prepare_threshold": None}}}
        base.MIDDLEWARE, base.STORAGES = [], {"contract_documents": {"BACKEND": "remote"}}
        env = {"LUMISPIXEL_GALLERY_UAT_ISOLATED": "1", "TEST_DB_PASSWORD": "synthetic",
               "LUMISPIXEL_GALLERY_UAT_STAGE": "ownership", "TEST_DB_NAME": "lumispixel_local"}
        with patch.dict("sys.modules", {"config.settings": base}), patch.dict(os.environ, env, clear=True):
            profile = runpy.run_module("config.settings_gallery_uat")
            db = profile["DATABASES"]["default"]
            self.assertEqual((db["HOST"], db["NAME"]), ("127.0.0.1", "lumispixel_uat"))
            self.assertNotIn("OPTIONS", db)
            self.assertEqual(profile["GALLERY_STORAGE_BACKEND"], "local")
            self.assertEqual(profile["USER_UPLOAD_STORAGE_BACKEND"], "local")
            self.assertNotIn("contract_documents", profile["STORAGES"])
            self.assertEqual(base.DATABASES["default"]["HOST"], "remote")
            self.assertIs(profile["GALLERY_DELETION_EXECUTION_ENABLED"], False)
            for key, value in (("TEST_DB_HOST", "remote"), ("TEST_DB_PASSWORD", ""),
                               ("TEST_DB_NAME", "lumispixel_uat"), ("TEST_DB_PORT", "0")):
                with patch.dict(os.environ, {key: value}), self.assertRaises(ImproperlyConfigured):
                    runpy.run_module("config.settings_gallery_uat")
            base.DEBUG = False
            with self.assertRaises(ImproperlyConfigured):
                runpy.run_module("config.settings_gallery_uat")

    def test_seed_refuses_ordinary_test_settings(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with self.assertRaisesMessage(CommandError, "isolated gallery UAT"):
            call_command("prepare_gallery_uat")

    def test_reject_nonlocal_targets(self):
        for change in (dict(debug=False), dict(environment="prod"), dict(storage="b2"), dict(uploads="b2"),
                       *(dict(database=self.local["database"] | override) for override in (
                           dict(ENGINE="sqlite"), dict(HOST="db.example.test"), dict(NAME="production"),
                           dict(OPTIONS={"hostaddr": "192.0.2.1"}), dict(OPTIONS={"service": "other"})))):
            with self.subTest(change=change), self.assertRaises(ImproperlyConfigured):
                local_flags("review", **(self.local | change))

    def test_remote_peer_cannot_spoof_loopback(self):
        view = loopback_only(lambda request: HttpResponse())
        request = RequestFactory().get("/", REMOTE_ADDR="192.0.2.5", HTTP_X_FORWARDED_FOR="127.0.0.1")
        self.assertEqual(view(request).status_code, 403)
        self.assertEqual(view(RequestFactory().get("/")).status_code, 200)

    def test_workspace_gate_requires_boolean_true(self):
        tag = Template("{% load gallery_governance %}{% management_enabled as enabled %}{% if enabled %}on{% endif %}")
        for value in (True, False, 1, "false", "true", None):
            with self.settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=value):
                self.assertEqual(tag.render(Context()), "on" if value is True else "")


@override_settings(**stage_flags("review"))
class ActivationJourneyTests(IntegratedFixtures, TestCase):
    def test_rollback_rejects_old_whole_gallery_execution_and_preserves_review(self):
        self.approve(whole=True)
        self.check_rollback()

    def test_rollback_rejects_old_asset_execution_and_preserves_review(self):
        self.approve()
        self.check_rollback()

    def check_rollback(self):
        events = self.row.events.count()
        for stage in ("review", "ownership", "off", "review"):
            with self.settings(**stage_flags(stage)):
                self.assertEqual(self.client.post(self.review, self.execute).status_code, 404)
                self.retained()
                self.assertEqual(self.row.status, "review")
                self.assertEqual(self.row.events.count(), events)
                self.assertFalse(GalleryStorageDeletion.objects.exists())

    def test_stale_nomination_and_duplicate_consent_are_denied(self):
        self.client.force_login(self.studio)
        url = reverse("galleries:nominate_owner", args=[self.gallery.pk, self.second.pk])
        for value in ("false", False):
            with self.settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=value):
                self.assertEqual(self.client.post(url).status_code, 404)
                self.assertNotContains(self.client.get(reverse("galleries:ownership_roster",
                                                              args=[self.gallery.pk])), "Nominate as owner")
        self.assertFalse(self.gallery.ownership_nominations.exists())
        self.client.force_login(self.owner)
        propose = reverse("galleries:propose_ownership_transfer", args=[self.invite.pk])
        for data in (dict(confirm=["no", "yes"], replacement_email=self.other.email),
                     dict(confirm="yes", replacement_email=[self.owner.email, self.other.email])):
            self.assertEqual(self.client.post(propose, data).status_code, 404)
        self.assertFalse(self.gallery.ownership_relinquishments.exists())

    def test_referral_remains_available_with_last_owner_dependency(self):
        with self.settings(**stage_flags("off")):
            response = self.client.get(reverse("accounts:account-settings"))
            self.assertContains(response, "last registered owner of 1 gallery")
            self.assertContains(response, reverse("support_help_center"))
            self.assertContains(response, "Request review")
            self.assertTrue(self.gallery.client_owners.filter(user=self.owner).exists())

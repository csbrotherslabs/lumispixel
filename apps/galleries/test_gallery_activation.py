from unittest import TestCase
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured

from config.gallery_activation import gallery_flags, local_blockers


class GalleryActivationTests(TestCase):
    def setUp(self):
        self.env = {"DJANGO_SETTINGS_MODULE": "config.settings"}
        self.database = {"ENGINE": "django.db.backends.postgresql", "HOST": "127.0.0.1",
                         "NAME": "lumispixel_local", "OPTIONS": {"application_name": "lumispixel-dev"}}
        self.local = dict(debug=True, database=self.database, environment="dev", storage="local", uploads="local")
        self.prod = dict(self.local, debug=False, environment="prod", storage="b2", uploads="b2")

    def check_flags(self, profile, ownership=False, requests=False, assets=False, execution=False):
        result = gallery_flags(env=self.env, **profile)
        self.assertEqual(result, {
            "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED": ownership,
            "GALLERY_DELETION_REQUESTS_ENABLED": requests,
            "GALLERY_ASSET_REMOVAL_ENABLED": assets,
            "GALLERY_DELETION_EXECUTION_ENABLED": execution,
        })
        self.assertTrue(all(type(value) is bool for value in result.values()))

    def test_local_default_and_rollback(self):
        self.check_flags(self.local, True, True, True, True)
        self.env["LUMISPIXEL_GALLERY_STAGE"] = "off"
        self.check_flags(self.local)
        self.env["LUMISPIXEL_GALLERY_STAGE"] = "ownership"
        self.check_flags(self.local, True)

    def test_environment_cannot_unlock_production_or_override_lower_stages(self):
        self.env.update(LUMISPIXEL_GALLERY_UAT_STAGE="review", LUMISPIXEL_GALLERY_UAT_ISOLATED="1",
                        GALLERY_DELETION_EXECUTION_ENABLED="1", GALLERY_ASSET_REMOVAL_ENABLED="1",
                        GALLERY_OWNERSHIP_MANAGEMENT_ENABLED="1", GALLERY_DELETION_REQUESTS_ENABLED="1")
        self.check_flags(self.prod)
        self.check_flags(self.local, True, True, True, True)
        for stage in ("off", "ownership", "requests", "review"):
            self.env["LUMISPIXEL_GALLERY_STAGE"] = stage
            self.check_flags(self.prod)
            self.check_flags(self.local, stage != "off", stage in ("requests", "review"), stage == "review")

    def test_execution_requires_every_local_boundary(self):
        for host in ("localhost", "127.0.0.1", "::1"):
            self.check_flags(dict(self.local, database=dict(self.database, HOST=host)), True, True, True, True)
        with patch.dict(self.env, {"LUMISPIXEL_GALLERY_STAGE": "review"}):
            self.check_flags(self.local, True, True, True)
        self.check_flags(self.local, True, True, True, True)

    def test_unknown_stage_blocks_startup(self):
        self.env["LUMISPIXEL_GALLERY_STAGE"] = "execute"
        with self.assertRaises(ImproperlyConfigured):
            self.check_flags(self.local)

    def test_nonlocal_and_ambiguous_targets_stay_off(self):
        for change in (dict(debug=False), dict(environment="prod"), dict(storage="b2"), dict(uploads="b2")):
            self.check_flags(dict(self.local, **change))
        for change in (dict(HOST="remote.invalid"), dict(NAME="lumispixel_uat"), dict(NAME="production"),
                       dict(OPTIONS={"hostaddr": "192.0.2.1"}), dict(ENGINE="django.db.backends.sqlite3")):
            self.check_flags(dict(self.local, database=dict(self.database, **change)))
        for name in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"):
            with patch.dict(self.env, {name: "override"}):
                self.check_flags(self.local)

    def test_profiles_do_not_inherit_local_default(self):
        for module in ("config.settings_test", "config.settings_gallery_uat", ""):
            self.env["DJANGO_SETTINGS_MODULE"] = module
            self.check_flags(self.local)

    @patch("config.gallery_activation.PRODUCTION_CEILING", "review")
    def test_future_approved_rollout_and_rollback(self):
        self.check_flags(self.prod)
        for stage, flags in (("ownership", (True,)), ("requests", (True, True)),
                             ("review", (True, True, True)), ("off", ())):
            self.env["LUMISPIXEL_GALLERY_STAGE"] = stage
            self.check_flags(self.prod, *flags)

    def test_diagnostics_return_only_failed_checks(self):
        self.assertEqual(local_blockers(env=self.env, **self.local), ())
        db = dict(self.database, HOST="example.invalid", NAME="private", PASSWORD="private")
        profile = dict(self.local, database=db, storage="b2")
        self.assertEqual(local_blockers(env=self.env, **profile), (
            "gallery_storage_not_local", "database_host_not_loopback",
            "database_name_not_lumispixel_local",
        ))
        self.check_flags(profile)

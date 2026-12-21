import unittest
from .iw17_restore_tools import Endpoint, child_environment, new_target


class RestoreToolTests(unittest.TestCase):
    def test_command_arguments_are_explicit_and_non_destructive(self):
        endpoint = Endpoint("127.0.0.1", 5432, "local_role", "test_lumispixel")
        target = new_target()
        dump = endpoint.dump_args("pg_dump", "drill.dump")
        restore = endpoint.restore_args("pg_restore", "drill.dump", target)
        self.assertIn("--dbname=test_lumispixel", dump)
        self.assertIn("--dbname=" + target, restore)
        self.assertIn("--single-transaction", restore)
        self.assertIn("--exit-on-error", restore)
        for forbidden in ("--clean", "--create", "--password"):
            self.assertNotIn(forbidden, restore)

    def test_rejects_unsafe_source_and_target(self):
        for host, source in (("db.example.invalid", "test_db"), ("localhost", "test_db"),
                             ("127.0.0.1", "production"), ("::1", "test_db?host=remote"),
                             ("::1", new_target())):
            with self.subTest(host=host, source=source), self.assertRaises(ValueError):
                Endpoint(host, 5432, "role", source)
        endpoint = Endpoint("::1", 5432, "role", "test_db")
        for target in ("production", "test_db", "test_other", "test_iw17_restore_invalid"):
            with self.assertRaises(ValueError):
                endpoint.restore_args("pg_restore", "drill.dump", target)

    def test_child_environment_drops_provider_and_libpq_overrides(self):
        endpoint = Endpoint("127.0.0.1", 5432, "role", "test_db")
        target = new_target()
        env = child_environment(endpoint, "synthetic-test", target=target, parent={
            "PATH": "local", "PGHOSTADDR": "remote", "PGSERVICE": "remote",
            "PGOPTIONS": "danger", "DATABASE_URL": "remote", "B2_ACCESS_KEY_ID": "secret",
            "CELERY_BROKER_URL": "remote", "TEST_DB_NAME": "production"})
        self.assertEqual(env["TEST_DB_NAME"], target)
        self.assertEqual(env["TEST_DB_HOST"], "127.0.0.1")
        self.assertEqual(env["DATABASE_URL"], "")
        self.assertEqual(env["DJANGO_SETTINGS_MODULE"], "config.settings_test")
        for key in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "B2_ACCESS_KEY_ID", "CELERY_BROKER_URL"):
            self.assertNotIn(key, env)
        with self.assertRaises(ValueError):
            child_environment(endpoint, "")

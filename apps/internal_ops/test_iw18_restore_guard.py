import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import iw18_restore_guard as guard

NAME = "test_iw18_restore_" + "a"*32
URL = "postgresql://drill_role:fake%40password@127.0.0.1:5432/" + NAME


class RestoreGuardTests(unittest.TestCase):
    def test_url_requires_numeric_loopback_exact_name_port_and_credentials(self):
        for url in (URL.replace("127.0.0.1", "db.example.invalid"),
                    URL.replace("127.0.0.1", "localhost"),
                    URL.replace(NAME, "production_restore"),
                    URL.replace(":5432", ""), URL+"?host=remote", URL+"#x",
                    URL.replace("fake%40password", "%00"),
                    URL.replace(":fake%40password", ""), URL.replace(NAME, NAME+"/other"),
                    "\n"+URL):
            with self.subTest(url=url), self.assertRaises(guard.RestoreRefused):
                guard.RestoreTarget.from_url(url)

    def test_explicit_ipv6_and_secret_not_in_arguments_repr(self):
        target = guard.RestoreTarget.from_url(URL.replace("127.0.0.1", "[::1]"))
        self.assertEqual(target.host, "::1")
        self.assertEqual(target.password, "fake@password")
        self.assertNotIn("fake", repr(target))
        self.assertNotIn("fake", " ".join(target.args()))

    def test_clean_environment(self):
        target = guard.RestoreTarget.from_url(URL)
        env = target.verify_environment({"PATH": "local", "PGSERVICE": "danger",
             "PGHOSTADDR": "remote", "DATABASE_URL": "remote",
             "DB_POOL_URL": "remote", "CELERY_BROKER_URL": "remote",
             "B2_ACCESS_KEY_ID": "secret", "DJANGO_SETTINGS_MODULE": "production"})
        for key in ("PGSERVICE", "PGHOSTADDR", "DB_POOL_URL", "CELERY_BROKER_URL",
                    "B2_ACCESS_KEY_ID"):
            self.assertNotIn(key, env)
        self.assertEqual(env["TEST_DB_NAME"], NAME)
        self.assertEqual(env["DATABASE_URL"], "")
        self.assertEqual(env["PYTHON_DOTENV_DISABLED"], "1")
        self.assertEqual(env["DJANGO_SETTINGS_MODULE"], "config.settings_test")
        self.assertEqual(env["DB_TRANSACTION_POOLING"], "0")

    def test_opt_in_required_before_io(self):
        with patch.object(guard, "restore_archive") as restore, patch("sys.stderr"):
            self.assertEqual(guard.main({"RESTORE_DATABASE_URL": URL}), 1)
            restore.assert_not_called()

    def test_write_requires_all_identity_privilege_exclusive_empty_checks(self):
        target = guard.RestoreTarget.from_url(URL)
        expected = [NAME, "drill_role", "127.0.0.1", 5432, True, True, True]
        with TemporaryDirectory() as temp:
            archive = Path(temp)/"backup.dump"
            archive.touch()
            for index, wrong in enumerate(("other", "superuser", "remote", 1234, False, False, False)):
                result = expected.copy()
                result[index] = wrong
                with self.subTest(index=index), patch.object(guard.shutil,"which",side_effect=lambda x:x), \
                     patch.object(guard,"_run",side_effect=[None,json.dumps(result).encode()]) as run:
                    with self.assertRaises(guard.RestoreRefused):
                        guard.restore_archive(target, archive)
                    self.assertEqual(run.call_count, 2)

    def test_success_command_transactional_no_clean_or_create(self):
        target = guard.RestoreTarget.from_url(URL)
        with TemporaryDirectory() as temp:
            archive = Path(temp)/"backup.dump"
            archive.touch()
            evidence = json.dumps([NAME, "drill_role", "127.0.0.1", 5432, True, True, True])
            with patch.object(guard.shutil,"which",side_effect=lambda x:x), \
                 patch.object(guard,"_run",side_effect=[None,evidence.encode(),None]) as run:
                guard.restore_archive(target, archive)
            args = run.call_args.args[0]
            self.assertIn("--single-transaction",args)
            self.assertIn("--exit-on-error",args)
            for item in ("--clean","--create","fake@password",URL):
                self.assertNotIn(item,args)
            self.assertEqual(run.call_count,3)

    def test_subprocess_failure_redacted(self):
        with patch.object(guard.subprocess,"run",side_effect=subprocess.TimeoutExpired("secret",1)):
            with self.assertRaisesRegex(guard.RestoreRefused,"Archive validation could not complete") as failure:
                guard._run(["secret"],{},"Archive validation")
            self.assertNotIn("secret",str(failure.exception))

    def test_cli_never_claims_success_if_verifier_fails(self):
        with patch.object(guard,"restore_archive"), \
             patch.object(guard,"_run",side_effect=guard.RestoreRefused("Canonical restore verification failed.")), \
             patch("sys.stderr"), patch("sys.stdout") as stdout:
            self.assertEqual(guard.main({"IW18_ISOLATED_RESTORE":"1",
                         "RESTORE_DATABASE_URL":URL,"BACKUP_FILE":"synthetic"}),1)
            stdout.write.assert_not_called()

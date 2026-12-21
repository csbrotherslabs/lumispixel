"""Explicit local-only operator restore of a trusted archive into a fresh DB."""
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .iw17_restore_tools import LOOPBACK, local_child_environment

TARGET = re.compile(r"test_iw18_restore_[0-9a-f]{32}\Z")
ROLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}\Z")
# Read-only preflight; no interpolation of user input. Require a fresh
# template0-like DB, dedicated unprivileged owner, no other sessions.
PREFLIGHT = """
SELECT json_build_array(current_database(), current_user, host(inet_server_addr()),
    inet_server_port(),
    NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
      AND NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member=r.oid)
      AND d.datdba=r.oid,
    NOT EXISTS (SELECT 1 FROM pg_stat_activity WHERE datname=current_database()
                AND pid<>pg_backend_pid()),
    NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname NOT IN
                ('pg_catalog','pg_toast','information_schema','public'))
      AND NOT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                      WHERE n.nspname='public')
      AND NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                      WHERE n.nspname='public')
      AND NOT EXISTS (SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
                      WHERE n.nspname='public')
      AND NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname<>'plpgsql')
      AND NOT EXISTS (SELECT 1 FROM pg_event_trigger)
      AND NOT EXISTS (SELECT 1 FROM pg_publication)
      AND NOT EXISTS (SELECT 1 FROM pg_foreign_data_wrapper))
FROM pg_roles r JOIN pg_database d ON d.datname=current_database()
WHERE r.rolname=current_user
"""

VERIFY = """
import os
import dotenv
dotenv.load_dotenv = lambda *a, **k: False
import django
django.setup()
from django.conf import settings
from django.db import connection
from django.core.management import call_command
from apps.internal_ops.iw3_fixtures import assert_test_database
assert_test_database()
if (settings.CELERY_BROKER_URL != 'memory://' or
    settings.CELERY_RESULT_BACKEND != 'cache+memory://' or
    settings.USER_UPLOAD_STORAGE_BACKEND != 'local' or
    settings.GALLERY_STORAGE_BACKEND != 'local' or
    settings.EMAIL_BACKEND != 'django.core.mail.backends.locmem.EmailBackend' or
    settings.VISUAL_SEARCH_DATABASE_URL or settings.AUTH_LOGIN_THROTTLE_REDIS_ENABLED):
    raise RuntimeError('External infrastructure isolation failed.')
with connection.cursor() as cursor:
    cursor.execute('SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port()')
    if cursor.fetchone() != (os.environ['TEST_DB_NAME'], os.environ['TEST_DB_USER'],
                              os.environ['TEST_DB_HOST'], int(os.environ['TEST_DB_PORT'])):
        raise RuntimeError('Unexpected restore target.')
call_command('verify_database_restore')
call_command('check')
"""


class RestoreRefused(RuntimeError):
    """Only fixed sanitized messages may be exposed to the caller."""


@dataclass(frozen=True)
class RestoreTarget:
    host: str
    port: int
    user: str
    name: str
    password: str = field(repr=False)

    def __post_init__(self):
        if (self.host not in LOOPBACK or type(self.port) is not int or
            not 1 <= self.port <= 65535 or not isinstance(self.user, str) or
            not ROLE.fullmatch(self.user) or not isinstance(self.name, str) or
            not TARGET.fullmatch(self.name) or not isinstance(self.password, str) or
            not self.password or "\x00" in self.password):
            raise RestoreRefused("Invalid isolated restore target.")

    @classmethod
    def from_url(cls, url):
        try:
            if not isinstance(url, str) or any(ord(c) <= 32 for c in url):
                raise ValueError
            p = urlsplit(url)
            if (p.scheme not in ("postgresql", "postgres") or p.query or p.fragment
                or "?" in url or "#" in url or p.port is None or not p.username or not p.password
                or not p.path.startswith("/") or "/" in p.path[1:]):
                raise ValueError
            return cls(p.hostname, p.port, unquote(p.username), p.path[1:], unquote(p.password))
        except (ValueError, TypeError, AttributeError):
            raise RestoreRefused("Invalid isolated restore target.") from None

    def args(self):
        return ["--host="+self.host, "--port="+str(self.port), "--username="+self.user,
                "--dbname="+self.name, "--no-password"]

    def environment(self, parent=None):
        env = local_child_environment(self.password, parent=parent)
        env["PGSSLMODE"] = "disable"  # disposable numeric loopback only
        return env

    def verify_environment(self, parent=None):
        env = self.environment(parent)
        env.update(DJANGO_SETTINGS_MODULE="config.settings_test", DJANGO_DEBUG="1",
                   DATABASE_URL="", DB_TRANSACTION_POOLING="0", LUMISPIXEL_TEST_SQLITE="0",
                   TEST_DB_NAME=self.name, TEST_DB_HOST=self.host, TEST_DB_PORT=str(self.port),
                   TEST_DB_USER=self.user, TEST_DB_PASSWORD=self.password)
        return env


def _run(args, env, label, *, output=False, timeout=600):
    try:
        result = subprocess.run(args, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE if output else subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise RestoreRefused(label + " could not complete.") from None
    if result.returncode:
        raise RestoreRefused(label + " failed.")
    return result.stdout


def restore_archive(target, archive):
    """Validate then restore; never create/drop/clean/reuse a database."""
    archive = Path(archive).resolve()
    if not archive.is_file():
        raise RestoreRefused("Backup archive is not a readable file.")
    psql, pg_restore = shutil.which("psql"), shutil.which("pg_restore")
    if not psql or not pg_restore:
        raise RestoreRefused("Compatible psql and pg_restore are required.")
    env = target.environment()
    _run([pg_restore, "--list", str(archive)], env, "Archive validation")
    result = _run([psql, *target.args(), "--no-psqlrc", "--tuples-only", "--no-align",
                   "--quiet", "--set=ON_ERROR_STOP=1", "--command="+PREFLIGHT],
                  env, "Target preflight", output=True, timeout=30)
    try:
        observed = json.loads(result)
    except (ValueError, TypeError):
        raise RestoreRefused("Target preflight did not return valid evidence.") from None
    expect = [target.name, target.user, target.host, target.port, True, True, True]
    if (not isinstance(observed, list) or observed != expect or
        type(observed[3]) is not int or any(type(value) is not bool for value in observed[4:])):
        raise RestoreRefused("Target identity, privileges, exclusivity or emptiness failed.")
    _run([pg_restore, *target.args(), "--single-transaction", "--exit-on-error",
          "--no-owner", "--no-acl", str(archive)], env, "Atomic restore")


def main(parent=None):
    parent = os.environ if parent is None else parent
    try:
        if parent.get("IW18_ISOLATED_RESTORE") != "1":
            raise RestoreRefused("Explicit disposable restore authorization required.")
        target = RestoreTarget.from_url(parent.get("RESTORE_DATABASE_URL", ""))
        archive = parent.get("BACKUP_FILE")
        if not archive:
            raise RestoreRefused("Backup archive is required.")
        restore_archive(target, archive)
        _run([sys.executable, "-c", VERIFY], target.verify_environment(parent),
             "Canonical restore verification")
    except (RuntimeError, OSError, ValueError) as exc:
        # Do not print paths, URI, subprocess output, passwords, or raw errors.
        print(str(exc) if isinstance(exc, RestoreRefused) else "Restore refused.", file=sys.stderr)
        return 1
    print("Isolated restore and canonical database verification passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

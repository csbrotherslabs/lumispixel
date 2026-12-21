"""Strict, local-only command construction for the synthetic PostgreSQL drill."""
import os
import re
from dataclasses import dataclass
from uuid import uuid4

TARGET = re.compile(r"test_iw17_restore_[0-9a-f]{32}\Z")
SOURCE = re.compile(r"test_[A-Za-z0-9_]{1,58}\Z")
LOOPBACK = {"127.0.0.1", "::1"}


@dataclass(frozen=True)
class Endpoint:
    host: str
    port: int
    user: str
    source: str

    def __post_init__(self):
        if (self.host not in LOOPBACK or type(self.port) is not int or
                not 1 <= self.port <= 65535 or not self.user or
                not SOURCE.fullmatch(self.source) or TARGET.fullmatch(self.source)):
            raise ValueError("Isolated loopback test database required.")

    def check_target(self, target):
        if not TARGET.fullmatch(target) or target == self.source:
            raise ValueError("Invalid disposable restore target.")

    def dump_args(self, executable, archive):
        return [executable, *self._connection_args(self.source), "--format=custom",
                "--no-owner", "--no-acl", "--file=" + str(archive)]

    def restore_args(self, executable, archive, target):
        self.check_target(target)
        # No --create, --clean, production connection URI or shell.
        return [executable, *self._connection_args(target), "--single-transaction",
                "--exit-on-error", "--no-owner", "--no-acl", str(archive)]

    def _connection_args(self, database):
        return ["--host=" + self.host, "--port=" + str(self.port),
                "--username=" + self.user, "--dbname=" + database, "--no-password"]


def new_target():
    return "test_iw17_restore_" + uuid4().hex


def local_child_environment(password, *, parent=None):
    """Only pass system execution variables plus explicit isolated DB inputs."""
    if not password:
        raise ValueError("Explicit local test database password required.")
    parent = os.environ if parent is None else parent
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
               "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL",
               "VIRTUAL_ENV"}
    env = {key: value for key, value in parent.items() if key.upper() in allowed}
    env.update(PGPASSWORD=password, PGCONNECT_TIMEOUT="5", PYTHONUTF8="1",
               PYTHON_DOTENV_DISABLED="1")
    return env


def child_environment(endpoint, password, *, target=None, parent=None):
    env = local_child_environment(password, parent=parent)
    if target is not None:
        endpoint.check_target(target)
        env.update(DJANGO_SETTINGS_MODULE="config.settings_test", DJANGO_DEBUG="1",
                   DATABASE_URL="", DB_TRANSACTION_POOLING="0", LUMISPIXEL_TEST_SQLITE="0",
                   TEST_DB_HOST=endpoint.host, TEST_DB_PORT=str(endpoint.port),
                   TEST_DB_USER=endpoint.user, TEST_DB_PASSWORD=password, TEST_DB_NAME=target)
    return env

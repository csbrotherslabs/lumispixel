"""Launch the LumisPixel development stack from the existing checkout."""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
VENV = ROOT / "env_lumispixel"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
HOST = "127.0.0.1"
ORIGIN = "http://127.0.0.1:8000"
BUCKET = "lumispixel-production-media"
ENDPOINT = "https://s3.us-east-005.backblazeb2.com"


class Stop(Exception):
    """Operator-safe error. Never include credentials or connection strings."""


def require(condition, message):
    if not condition:
        raise Stop(message)


def enabled(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y", "t"}


def read_env(path):
    from dotenv import dotenv_values
    require(path.is_file(), f"Missing {path.relative_to(ROOT)}")
    return {k: v for k, v in dotenv_values(path, encoding="utf-8-sig", interpolate=False).items()
            if v is not None}


def configure(values, inherited):
    expected = {
        "GALLERY_STORAGE_BACKEND": "b2", "GALLERY_STORAGE_ENVIRONMENT": "dev",
        "USER_UPLOAD_STORAGE_BACKEND": "b2", "B2_BUCKET_NAME": BUCKET,
        "B2_REGION": "us-east-005", "B2_ENDPOINT_URL": ENDPOINT,
        "B2_SITE_BUCKET_NAME": "lumispixel-dev-site-media",
        "B2_PRIVATE_UPLOAD_BUCKET_NAME": "lumispixel-dev-private-media",
        "DJANGO_PUBLIC_BASE_URL": ORIGIN, "MEDIA_DELIVERY_BASE_URL": "http://127.0.0.1:8787",
        "SITE_MEDIA_DELIVERY_BASE_URL": "https://site-media-dev.lumispixel.com",
        "CELERY_BROKER_URL": "redis://127.0.0.1:6379/0",
        "CELERY_RESULT_BACKEND": "redis://127.0.0.1:6379/1",
    }
    for key, value in expected.items():
        require(values.get(key, "").rstrip("/") == value, f"Check development {key} in .env")
    for key in ("DJANGO_DEBUG", "SOCIAL_PREVIEWS_ENABLED", "SOCIAL_PHOTO_EXPORTS_ENABLED",
                "DB_SSL_REQUIRE", "DB_TRANSACTION_POOLING"):
        require(enabled(values.get(key)), f"Enable {key} in the development .env")
    for key in ("DJANGO_SECRET_KEY", "B2_ACCESS_KEY_ID", "B2_SECRET_ACCESS_KEY",
                "B2_SITE_ACCESS_KEY_ID", "B2_SITE_SECRET_ACCESS_KEY",
                "B2_PRIVATE_UPLOAD_ACCESS_KEY_ID", "B2_PRIVATE_UPLOAD_SECRET_ACCESS_KEY"):
        require(values.get(key), f"Missing {key} in .env")
    require(len(values.get("MEDIA_SIGNING_SECRET", "")) >= 32, "Check MEDIA_SIGNING_SECRET")
    for key, db in (("DATABASE_URL", "lumispixel_dev"), ("DB_POOL_URL", "lumispixel-dev-pool"),
                    ("VISUAL_SEARCH_DATABASE_URL", "lumispixel_visual_search_test"),
                    ("VISUAL_SEARCH_INTEGRATION_DATABASE_URL", "lumispixel_visual_search_test")):
        if key.startswith("VISUAL") and not values.get(key):
            continue
        url = urlsplit(values.get(key, ""))
        require(url.scheme in ("postgres", "postgresql") and url.hostname and url.path == "/" + db,
                f"Expected development database {db} in {key}")
    # Do not inherit stale project settings, test selectors or Celery CLI overrides.
    env = {k: v for k, v in inherited.items() if not k.upper().startswith(
        ("DJANGO_", "B2_", "GALLERY_", "CELERY_", "SOCIAL_", "DB_", "VISUAL_SEARCH_",
         "MEDIA_", "SITE_MEDIA_", "USER_UPLOAD_", "SS1_", "DATABASE_URL", "PYTHON_DOTENV_"))}
    env.update(values)
    env.update(DJANGO_SETTINGS_MODULE="config.settings", VIRTUAL_ENV=str(VENV),
               PYTHONUNBUFFERED="1", PATH=str(PYTHON.parent) + os.pathsep + inherited.get("PATH", ""))
    conflicts = sorted(k for k in inherited if k in env and env[k] != inherited[k]
                       and (k in values or k == "DJANGO_SETTINGS_MODULE"))
    if conflicts:
        print("Overriding shell settings from project configuration:", ", ".join(conflicts))
    return env


def worker_plan(env):
    directory = ROOT / "cloudflare/media-worker"
    bindings = json.loads((directory / "wrangler.jsonc").read_text(encoding="utf-8"))["vars"]
    secrets = read_env(directory / ".dev.vars")
    for key in ("B2_ACCESS_KEY_ID", "B2_SECRET_ACCESS_KEY", "MEDIA_SIGNING_SECRET"):
        require(secrets.get(key), f"Missing Worker {key} in .dev.vars")
    require(secrets["MEDIA_SIGNING_SECRET"] == env["MEDIA_SIGNING_SECRET"],
            "Gallery Worker and Django signing secrets differ")
    require(secrets["B2_ACCESS_KEY_ID"] != env["B2_ACCESS_KEY_ID"],
            "Use the separate read-only development Worker credential")
    for key, value in (("B2_BUCKET_NAME", BUCKET), ("B2_ALLOWED_PREFIX", "private/dev/"),
                       ("B2_ENDPOINT_URL", ENDPOINT), ("B2_REGION", "us-east-005")):
        require(bindings.get(key) == value and secrets.get(key, value) == value,
                f"Unexpected development Worker binding {key}")
    node = shutil.which("node")
    cli = directory / "node_modules/wrangler/bin/wrangler.js"
    require(node, "Install Node.js for the gallery Worker")
    require(cli.is_file(), "Run npm ci --prefix cloudflare/media-worker once")
    # Wrangler reads its own .dev.vars. Never pass Django credentials to Node.
    safe = {"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR",
            "APPDATA", "LOCALAPPDATA", "COMSPEC", "PATHEXT", "HOMEDRIVE", "HOMEPATH", "LANG"}
    child = {k: v for k, v in os.environ.items() if k.upper() in safe}
    child["WRANGLER_SEND_METRICS"] = "false"
    return [node, str(cli), "dev", "--local", "--ip", HOST, "--port", "8787"], directory, child


def preflight():
    import django
    import redis
    django.setup()
    from django.conf import settings
    from django.db import connection
    from config.celery import app
    require(settings.DEBUG and settings.GALLERY_STORAGE_BACKEND == "b2"
            and settings.GALLERY_STORAGE_ENVIRONMENT == "dev" and settings.PUBLIC_BASE_URL == ORIGIN
            and settings.SOCIAL_PREVIEWS_ENABLED and settings.SOCIAL_PHOTO_EXPORTS_ENABLED
            and not getattr(settings, "SS1_SITE_FIXTURE", False), "Effective Django settings mismatch")
    require(connection.vendor == "postgresql" and connection.settings_dict["NAME"] == "lumispixel-dev-pool",
            "Unexpected Django database")
    print("[Checking] PostgreSQL development pool")
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            require(cursor.fetchone()[0] == "lumispixel_dev", "Pool does not target lumispixel_dev")
    finally:
        connection.close()
    print("[OK] PostgreSQL development pool, B2 private/dev/, previews and exports")
    for key, url in (("CELERY_BROKER_URL", app.conf.broker_url),
                     ("CELERY_RESULT_BACKEND", app.conf.result_backend)):
        require(url == os.environ[key], f"Effective {key} differs from .env")
        try:
            with redis.Redis.from_url(url, socket_connect_timeout=3, socket_timeout=3) as client:
                require(client.ping(), "Redis ping failed")
        except redis.RedisError:
            raise Stop(f"Start local Redis on port 6379 and check {key}") from None
    queues = {settings.CELERY_TASK_DEFAULT_QUEUE}
    queues.update(route["queue"] for route in settings.CELERY_TASK_ROUTES.values())
    print("[OK] Redis broker and results. Queues:", ", ".join(sorted(queues)))
    print("[OK] Site media uses hosted development Worker")
    return app, ",".join(sorted(queues))


def available(port):
    with socket.socket() as sock:
        try:
            sock.bind((HOST, port))
        except OSError:
            raise Stop(f"Port {port} unavailable. Stop the previous development process first.") from None


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(.4)
        return sock.connect_ex((HOST, port)) == 0


class Stack:
    def __init__(self):
        self.children = []

    def check(self):
        for name, proc in self.children:
            code = proc.poll()
            require(code is None, f"{name} exited with code {code}. See its output above.")

    def start(self, name, command, cwd=ROOT, env=None, ready=None):
        print("[Starting]", name)
        opts = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS
                else {"start_new_session": True})
        proc = subprocess.Popen(command, cwd=cwd, env=env, **opts)
        self.children.append((name, proc))
        deadline = time.monotonic() + 90
        while True:
            self.check()
            if ready is None or ready():
                break
            require(time.monotonic() < deadline, f"{name} did not become ready in 90 seconds")
            time.sleep(.4)
        print("[Started]" if ready is None else "[Ready]", name)

    def close(self):
        for name, proc in reversed(self.children):
            try:
                self.stop(name, proc)
            except (OSError, subprocess.TimeoutExpired):
                print(f"Check whether {name} (PID {proc.pid}) is still running.")
        self.children.clear()

    @staticmethod
    def stop(name, proc):
        if proc.poll() is not None:
            return
        print("[Stopping]", name)
        try:
            if WINDOWS:
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            if proc.poll() is None:
                if WINDOWS:
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], check=False)
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate without starting services")
    args = parser.parse_args()
    require(PYTHON.is_file(), "Existing env_lumispixel virtual environment is required")
    if Path(sys.prefix).resolve() != VENV.resolve():
        command = [str(PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]
        if WINDOWS:
            # subprocess quotes checkout paths containing spaces on Windows.
            child = subprocess.Popen(command)
            try:
                raise SystemExit(child.wait())
            except KeyboardInterrupt:
                raise SystemExit(child.wait())
        os.execv(str(PYTHON), command)
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    env = configure(read_env(ROOT / ".env"), os.environ)
    plan = worker_plan(env)
    for key in set(os.environ) - set(env):
        del os.environ[key]
    os.environ.update(env)
    app, queues = preflight()
    if args.check:
        return
    if enabled(env.get("EMAIL_DEV_LIVE_ENABLED")):
        print("[Notice] Development email delivery is enabled. Beat will run configured schedules.")
    for port in (8000, 8787):
        available(port)
    stack = Stack()
    celery = [str(PYTHON), "-m", "celery", "-A", "config"]
    node = f"lumispixel-dev-{os.getpid()}@localhost"
    schedule = Path.home() / ".lumispixel" / "dev"
    schedule.mkdir(parents=True, exist_ok=True)
    try:
        stack.start("Gallery Worker", *plan, ready=lambda: listening(8787))
        stack.start("Celery worker", celery + ["worker", "-P", "solo", "-c", "1", "-Q", queues,
                    "-n", node, "--loglevel=WARNING"], ready=lambda: bool(
                        app.control.ping(destination=[node], timeout=1)))
        stack.start("Django", [str(PYTHON), "manage.py", "runserver", HOST + ":8000", "--noreload"],
                    ready=lambda: listening(8000))
        stack.start("Celery Beat", celery + ["beat", "--loglevel=WARNING",
                    "--schedule", str(schedule / "celerybeat-schedule")])
        time.sleep(2)
        stack.check()
        print("LumisPixel development server:", ORIGIN, "| Ctrl+C to stop")
        while True:
            stack.check()
            time.sleep(1)
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        stack.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Development stack stopped.")
    except ImportError as exc:
        sys.exit(f"Missing or incompatible module {exc.name}. Check env_lumispixel dependencies.")
    except Stop as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit(f"Startup failed ({type(exc).__name__}). Check the development environment and dependencies.")

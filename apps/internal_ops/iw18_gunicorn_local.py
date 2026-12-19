"""Linux-only disposable Gunicorn launcher for explicit local tests.

No public bind, environment-selected command, existing server, or network target.
The caller must prove isolated test settings and close DB connections before fork.
"""
import os
import select
import signal
import sys
import threading
import time
from contextlib import contextmanager

WORKERS = 4
THREADS = 2


def _child(write_fd, app_factory):
    try:
        os.setsid()
        # Never inherit socket activation, re-exec sockets or external notify.
        for key in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES",
                    "GUNICORN_FD", "GUNICORN_PID", "NOTIFY_SOCKET"):
            os.environ.pop(key, None)
        from gunicorn.app.base import BaseApplication

        class LocalApplication(BaseApplication):
            def load_config(self):
                def ready(server):
                    host, port = server.LISTENERS[0].sock.getsockname()[:2]
                    if host != "127.0.0.1" or len(server.LISTENERS) != 1:
                        raise RuntimeError("Unexpected local listener")
                    os.write(write_fd, f"{port}\n".encode("ascii"))

                def worker_ready(worker):
                    os.write(write_fd, b"R")

                for key, value in {
                    "bind": "127.0.0.1:0", "workers": WORKERS,
                    "threads": THREADS, "worker_class": "gthread",
                    "preload_app": False, "timeout": 60,
                    "graceful_timeout": 10, "keepalive": 5,
                    "max_requests": 1000, "max_requests_jitter": 100,
                    "accesslog": None, "errorlog": "-", "loglevel": "critical",
                    "when_ready": ready, "post_worker_init": worker_ready,
                }.items():
                    self.cfg.set(key, value)
                # Newer Gunicorn versions expose a management socket.
                if "control_socket_disable" in self.cfg.settings:
                    self.cfg.set("control_socket_disable", True)

            def load(self):
                return app_factory()

        LocalApplication().run()
    except BaseException:
        os._exit(1)
    os._exit(0)


def _ready(fd, timeout=30):
    deadline = time.monotonic() + timeout
    payload = b""
    while time.monotonic() < deadline:
        if not select.select([fd], [], [], max(0, deadline-time.monotonic()))[0]:
            break
        chunk = os.read(fd, 64)
        if not chunk:
            break
        payload += chunk
        port, sep, workers = payload.partition(b"\n")
        if len(payload) > 64 or (sep and (not port.isdigit() or
                                          any(c != ord("R") for c in workers))):
            break
        if sep and len(workers) == WORKERS and 0 < int(port) <= 65535:
            return int(port)
    raise RuntimeError("Local Gunicorn workers failed to become ready")


def _stop(pid):
    # Master and its worker descendants have their own process group.
    # Signal master first so Gunicorn performs normal graceful cleanup.
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if os.waitpid(pid, os.WNOHANG)[0]:
            break
        time.sleep(.05)
    else:
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    # In case a crashed master left its worker group behind.
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


@contextmanager
def local_gunicorn(app_factory):
    if sys.platform != "linux" or threading.active_count() != 1:
        raise RuntimeError("Requires isolated single-threaded Linux test runner")
    read_fd, write_fd = os.pipe()
    try:
        pid = os.fork()
    except BaseException:
        os.close(read_fd)
        os.close(write_fd)
        raise
    if pid == 0:
        os.close(read_fd)
        _child(write_fd, app_factory)
    os.close(write_fd)
    try:
        port = _ready(read_fd)
        # Keep the pipe open for replacement worker notifications.
        yield f"http://127.0.0.1:{port}"
    finally:
        try:
            _stop(pid)
        finally:
            os.close(read_fd)

"""Explicit standalone local launcher acceptance (no Django/database needed)."""
import http.client
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from .iw18_gunicorn_local import WORKERS, local_gunicorn


def test_app_factory():
    def app(environ, start_response):
        start_response("200 OK", [("Content-Type", "text/plain")])
        # Test-only process identity, never export the values to logs.
        return [str(os.getpid()).encode("ascii")]
    return app


class LocalLauncherAcceptance(unittest.TestCase):
    def test_real_multiprocess_http_and_cleanup(self):
        with local_gunicorn(test_app_factory) as url:
            origin = urlsplit(url)
            self.assertEqual(origin.hostname, "127.0.0.1")

            def request(_):
                conn = http.client.HTTPConnection(origin.hostname, origin.port, timeout=5)
                try:
                    conn.request("GET", "/")
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    return int(response.read())
                finally:
                    conn.close()
            with ThreadPoolExecutor(max_workers=12) as pool:
                pids = set(pool.map(request, range(128)))
            self.assertGreaterEqual(len(pids), 2)
            self.assertLessEqual(len(pids), WORKERS)
        conn = http.client.HTTPConnection(origin.hostname, origin.port, timeout=1)
        try:
            with self.assertRaises(OSError):
                conn.connect()
        finally:
            conn.close()

"""Stdlib controls for direct WSGI timing and worker resource cleanup."""
import unittest
from threading import get_ident, Lock

from .iw17_attribution import HEADER, direct_request, encode_timing
from .iw17_workload import Operation, Stage, run_stage


class FakeResponse:
    def __init__(self, data):
        self.data = data
        self.closed = False

    def __iter__(self):
        return iter(self.data)

    def close(self):
        self.closed = True


class ConnectionContrastTests(unittest.TestCase):
    def test_wsgi_request_preserves_path_query_cookie_and_closes(self):
        response = FakeResponse([b"one", b"two"])
        def app(env, start):
            self.assertEqual(env["PATH_INFO"], "/internal/")
            self.assertEqual(env["QUERY_STRING"], "days=90")
            self.assertEqual(env["HTTP_COOKIE"], "sessionid=synthetic")
            self.assertTrue(env["wsgi.multithread"])
            timing = {"application_us": 100, "thread_cpu_us": 10,
                      "sql_execute_us": 20, "connect_us": 30, "queries": 1, "connections": 1}
            start("200 OK", [("Cache-Control", "no-store"), (HEADER, encode_timing(timing))])
            return response
        outcome, sample = direct_request(app, "/internal/?days=90", "sessionid=synthetic",
                                        Operation("admin", "command_center", 200))
        self.assertEqual(outcome, "ok")
        self.assertEqual(sample.body_bytes, 6)
        self.assertEqual(sample.tcp_ms, 0)
        self.assertEqual(sample.server["connections"], 1)
        self.assertTrue(response.closed)

    def test_wsgi_errors_fail_closed_and_release_response(self):
        for status, headers, data, expected in (
            ("500 Error", [], [b"error"], "unexpected_status"),
            ("200 OK", [], [b"ok"], "missing_no_store"),
            ("200 OK", [("Cache-Control","no-store")], [b"ok"], "missing_or_invalid_attribution"),
            ("200 OK", [], [b"x"*(4*1024*1024+1)], "response_too_large"),
        ):
            response = FakeResponse(data)
            def app(env, start):
                start(status, headers)
                return response
            outcome, sample = direct_request(app, "/internal/", "",
                                            Operation("admin", "command_center", 200))
            self.assertEqual(outcome, expected)
            self.assertIsNone(sample)
            self.assertTrue(response.closed)
        with self.assertRaises(ValueError):
            direct_request(None, "https://example.invalid/", "", Operation("admin","x",200))

    def test_worker_cleanup_runs_in_worker_even_on_failed_operation(self):
        seen, cleaned = set(), set()
        lock = Lock()
        def snapshot():
            return {"cluster_max_connections": 100, "superuser_reserved_connections": 3,
                    "reserved_connections": 0, "cluster_client_backends": 1,
                    "test_database_client_backends": 1, "test_database_active_backends": 1}
        def request(*_):
            with lock:
                seen.add(get_ident())
            return "unexpected_status"
        def cleanup():
            with lock:
                cleaned.add(get_ident())
        result = run_stage(Stage("failure", 3, 1), (Operation("admin","route",200),),
                           request, snapshot, worker_cleanup=cleanup)
        self.assertTrue(seen)
        self.assertTrue(seen <= cleaned)
        self.assertNotIn(get_ident(), cleaned)
        self.assertGreater(result["unexpected"], 0)

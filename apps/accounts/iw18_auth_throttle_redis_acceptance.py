"""Explicit disposable loopback Redis qualification; never touches unrelated keys.

Run directly with python -m unittest apps.accounts.iw18_auth_throttle_redis_acceptance
after authorizing a dedicated, nonproduction local Redis endpoint. Not auto-discovered.
"""
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import os
import time
import unittest
from urllib.parse import urlsplit
import uuid

from redis import Redis
from apps.accounts.login_throttle import LIMIT, RedisThrottle, ThrottleUnavailable, _redis_client


def _admit_process(url, key, barrier, output):
    client = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
    backend = RedisThrottle(client)
    try:
        barrier.wait(timeout=15)
        tokens = [uuid.uuid4().hex for _ in range(4)]
        output.put([t for t in tokens if backend.transition(key, "admit", t)])
    finally:
        client.close()


class RedisThrottleAcceptance(unittest.TestCase):
    def setUp(self):
        self.url = os.getenv("IW18_AUTH_TEST_REDIS_URL", "")
        parsed = urlsplit(self.url)
        if (parsed.scheme != "redis" or parsed.hostname not in {"127.0.0.1", "::1", "localhost"}
                or not parsed.port or parsed.username or parsed.password or parsed.query or parsed.fragment
                or not parsed.path.startswith("/") or not parsed.path[1:].isdigit()):
            raise RuntimeError("Explicit disposable loopback Redis test URL with port and database required.")
        self.client = Redis.from_url(self.url, socket_connect_timeout=2, socket_timeout=2)
        self.addCleanup(self.client.close)
        self.key = "iw18:isolated-test:" + uuid.uuid4().hex
        self.addCleanup(self.client.delete, self.key)
        self.backend = RedisThrottle(self.client)
        self.assertTrue(self.client.ping())
        self.assertFalse(self.client.exists(self.key))

    def test_multiprocess_atomic_admission_and_concurrent_failure(self):
        ctx = multiprocessing.get_context("spawn")
        barrier, output = ctx.Barrier(4), ctx.Queue()
        processes = [ctx.Process(target=_admit_process, args=(self.url, self.key, barrier, output))
                     for _ in range(4)]
        try:
            for p in processes:
                p.start()
            accepted = [t for _ in processes for t in output.get(timeout=20)]
            for p in processes:
                p.join(timeout=10)
                self.assertEqual(p.exitcode, 0)
            self.assertEqual(len(accepted), LIMIT)
            with ThreadPoolExecutor(max_workers=10) as pool:
                self.assertEqual(sum(pool.map(lambda t: self.backend.transition(self.key, "failure", t), accepted)), LIMIT)
            self.assertFalse(self.backend.transition(self.key, "admit", uuid.uuid4().hex))
            self.assertGreater(self.client.pttl(self.key), 0)
            self.assertLessEqual(self.client.pttl(self.key), 900000)
        finally:
            for p in processes:
                if p.is_alive():
                    p.terminate()
                if p.pid is not None:
                    p.join()
            output.close()
            output.join_thread()

    def test_success_preserves_pending_and_rejects_duplicate_completion(self):
        failure, success, pending = [uuid.uuid4().hex for _ in range(3)]
        for t in (failure, success, pending):
            self.assertTrue(self.backend.transition(self.key, "admit", t))
        self.backend.transition(self.key, "failure", failure)
        self.backend.transition(self.key, "success", success)
        self.backend.transition(self.key, "failure", pending)
        with self.assertRaises(ThrottleUnavailable):
            self.backend.transition(self.key, "failure", pending)
        for _ in range(9):
            self.assertTrue(self.backend.transition(self.key, "admit", uuid.uuid4().hex))
        self.assertFalse(self.backend.transition(self.key, "admit", uuid.uuid4().hex))

    def test_corrupt_state_fails_closed_without_replacement(self):
        self.client.set(self.key, "invalid-state", ex=60)
        with self.assertRaises(ThrottleUnavailable):
            self.backend.transition(self.key, "admit", uuid.uuid4().hex)
        self.assertEqual(self.client.get(self.key), b"invalid-state")

    def test_expired_attempt_cannot_authenticate(self):
        t = uuid.uuid4().hex
        self.backend.transition(self.key, "admit", t)
        # Force only this unique synthetic key to expire; do not change the policy window.
        self.client.pexpire(self.key, 10)
        for _ in range(100):
            if not self.client.exists(self.key):
                break
            time.sleep(.01)
        else:
            self.fail("Synthetic key did not expire.")
        with self.assertRaises(ThrottleUnavailable):
            self.backend.transition(self.key, "success", t)

    def test_denial_does_not_extend_window(self):
        tokens = [uuid.uuid4().hex for _ in range(LIMIT)]
        for t in tokens:
            self.backend.transition(self.key, "admit", t)
            self.backend.transition(self.key, "failure", t)
        before = self.client.pttl(self.key)
        time.sleep(.02)
        self.assertFalse(self.backend.transition(self.key, "admit", uuid.uuid4().hex))
        after = self.client.pttl(self.key)
        self.assertGreater(after, 0)
        self.assertLess(after, before)

    def test_actual_bounded_client_factory_uses_isolated_key(self):
        client = _redis_client(self.url, True)
        try:
            backend = RedisThrottle(client)
            token = uuid.uuid4().hex
            self.assertTrue(backend.transition(self.key, "admit", token))
            self.assertTrue(backend.transition(self.key, "success", token))
            self.assertFalse(self.client.exists(self.key))
        finally:
            client.close()
            _redis_client.cache_clear()

"""Isolated login admission and trusted-ingress regression contracts."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch
import uuid

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from redis.exceptions import ConnectionError

from apps.accounts.login_throttle import (
    LIMIT, LocalThrottle, RedisThrottle, ThrottleUnavailable, begin, finish, throttle_key,
)
from config.auth_throttle_policy import InvalidIngress, client_address, proxy_networks, redis_connection_policy


class TrustedIngressTests(SimpleTestCase):
    def test_untrusted_peer_cannot_spoof_forwarded_ip(self):
        self.assertEqual(client_address({
            "REMOTE_ADDR": "203.0.113.5", "HTTP_X_FORWARDED_FOR": "192.0.2.7"
        }, ("10.0.0.2/32",)), "203.0.113.5")

    def test_rightmost_non_proxy_wins_not_attacker_prefix(self):
        self.assertEqual(client_address({
            "REMOTE_ADDR": "10.0.0.2", "HTTP_X_FORWARDED_FOR": "192.0.2.7, 203.0.113.5, 10.0.0.3"
        }, ("10.0.0.2/32", "10.0.0.3/32")), "203.0.113.5")

    def test_invalid_trusted_headers_are_rejected(self):
        for forwarded in ("", "bad", "10.0.0.2", "203.0.113.5,,10.0.0.2",
                          ",".join(["203.0.113.5"] * 17), "x" * 2049):
            with self.subTest(forwarded=forwarded), self.assertRaises(InvalidIngress):
                client_address({"REMOTE_ADDR": "10.0.0.2", "HTTP_X_FORWARDED_FOR": forwarded},
                               ("10.0.0.2/32",))

    def test_malformed_peer_rejected_ipv6_mapped_ip_normalized(self):
        with self.assertRaises(InvalidIngress):
            client_address({"REMOTE_ADDR": "not-an-address"}, ())
        self.assertEqual(client_address({"REMOTE_ADDR": "::ffff:203.0.113.5"}, ()), "203.0.113.5")
        self.assertEqual(client_address({"REMOTE_ADDR": "2001:db8:0:0::1"}, ()), "2001:db8::1")

    def test_invalid_or_wildcard_proxy_networks_fail_startup(self):
        for value in ("0.0.0.0/0", "::/0", "10.0.0.1/24", "localhost"):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                proxy_networks([value])

    def test_tls_options_cannot_override_security_or_socket_policy(self):
        good = "rediss://redis.example.test/0?ssl_cert_reqs=required&ssl_ca_certs=%2Fpath%2Fca.pem"
        endpoint, tls = redis_connection_policy(good, debug=False)
        self.assertEqual(endpoint, "rediss://redis.example.test/0")
        self.assertEqual(tls, {"ssl_cert_reqs": "required", "ssl_ca_certs": "/path/ca.pem", "ssl_check_hostname": True})
        for url in ("", "redis://redis.example.test/0", "redis://127.0.0.1/0", "rediss://redis.example.test/0",
                    good + "&ssl_check_hostname=false", good + "&socket_timeout=99",
                    good + "&ssl_cert_reqs=none", good + "&ssl_ca_certs=/other"):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                redis_connection_policy(url, debug=False)
        with self.assertRaises(RuntimeError):
            redis_connection_policy("redis://remote.example.test/0", debug=True)
        self.assertEqual(redis_connection_policy("redis://127.0.0.1:16379/15", debug=True)[1], {})


@override_settings(AUTH_LOGIN_THROTTLE_REDIS_ENABLED=False, AUTH_LOGIN_TRUSTED_PROXY_CIDRS=[],
                   GALLERY_STORAGE_ENVIRONMENT="dev")
class LoginThrottleTests(SimpleTestCase):
    def setUp(self):
        self.key = "test-login:" + uuid.uuid4().hex
        self.backend = LocalThrottle()
        self.addCleanup(cache.delete, self.key)

    def test_concurrent_admission_reserves_only_ten_slots(self):
        tokens = [uuid.uuid4().hex for _ in range(40)]
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(lambda token: self.backend.transition(self.key, "admit", token), tokens))
        self.assertEqual(sum(results), LIMIT)
        self.assertEqual(sum(self.backend.transition(self.key, "failure", t)
                             for t, allowed in zip(tokens, results) if allowed), LIMIT)
        self.assertFalse(self.backend.transition(self.key, "admit", uuid.uuid4().hex))

    def test_success_clears_completed_failures_but_preserves_pending(self):
        old, success, pending = [uuid.uuid4().hex for _ in range(3)]
        self.assertTrue(self.backend.transition(self.key, "admit", old))
        self.assertTrue(self.backend.transition(self.key, "failure", old))
        for token in (success, pending):
            self.assertTrue(self.backend.transition(self.key, "admit", token))
        self.assertTrue(self.backend.transition(self.key, "success", success))
        self.assertTrue(self.backend.transition(self.key, "failure", pending))
        self.assertEqual(cache.get(self.key)["f"], 1)
        with self.assertRaises(ThrottleUnavailable):
            self.backend.transition(self.key, "failure", pending)

    def test_expired_abandoned_slot_cannot_complete(self):
        token = uuid.uuid4().hex
        with patch("apps.accounts.login_throttle.time.time", return_value=10):
            self.assertTrue(self.backend.transition(self.key, "admit", token))
        with patch("apps.accounts.login_throttle.time.time", return_value=911):
            with self.assertRaises(ThrottleUnavailable):
                self.backend.transition(self.key, "success", token)

    def test_sliding_failure_expiry(self):
        first, second = uuid.uuid4().hex, uuid.uuid4().hex
        with patch("apps.accounts.login_throttle.time.time", return_value=10):
            self.backend.transition(self.key, "admit", first)
            self.backend.transition(self.key, "failure", first)
        with patch("apps.accounts.login_throttle.time.time", return_value=800):
            self.backend.transition(self.key, "admit", second)
            self.backend.transition(self.key, "failure", second)
            self.assertEqual(cache.get(self.key)["until_ms"], 1700000)

    def test_keys_hmac_and_environment_separation(self):
        meta = {"REMOTE_ADDR": "203.0.113.5", "HTTP_X_FORWARDED_FOR": "192.0.2.7"}
        email = "somebody@example.test"
        key = throttle_key(meta, email)
        self.assertNotIn(email, key)
        self.assertNotIn("203.0.113.5", key)
        with self.settings(GALLERY_STORAGE_ENVIRONMENT="prod"):
            self.assertNotEqual(key, throttle_key(meta, email))
        with self.settings(AUTH_LOGIN_THROTTLE_REDIS_ENABLED=True):
            self.assertNotEqual(key, throttle_key(meta, email))
        self.assertNotEqual(key, throttle_key(meta, "someone-else@example.test"))

    def test_default_no_redis_connection(self):
        meta = {"REMOTE_ADDR": "203.0.113.5"}
        key = throttle_key(meta, "default@example.test")
        self.addCleanup(cache.delete, key)
        with patch("apps.accounts.login_throttle._redis_client") as factory:
            reservation = begin(meta, "default@example.test")
            finish(reservation, successful=True)
            factory.assert_not_called()

    def test_redis_fail_closed_no_local_fallback_or_raw_error(self):
        client = Mock()
        client.eval.side_effect = ConnectionError("secret endpoint")
        with self.settings(AUTH_LOGIN_THROTTLE_REDIS_ENABLED=True, AUTH_LOGIN_THROTTLE_REDIS_URL="not-read"):
            with patch("apps.accounts.login_throttle._redis_client", return_value=client), \
                 patch("apps.accounts.login_throttle.LocalThrottle") as local:
                with self.assertRaisesRegex(ThrottleUnavailable, "^Login admission unavailable.$"):
                    begin({"REMOTE_ADDR": "203.0.113.5"}, "person@example.test")
                local.assert_not_called()

    def test_redis_unknown_outcome_fails_closed(self):
        client = Mock()
        client.eval.return_value = -1
        with self.assertRaises(ThrottleUnavailable):
            RedisThrottle(client).transition(self.key, "success", uuid.uuid4().hex)

"""Login admission, failed attempts and expiry; no authentication or session writes."""
import hashlib
import hmac
import math
from functools import lru_cache
from threading import RLock
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from config.auth_throttle_policy import client_address, redis_connection_policy

LIMIT = 10
WINDOW_SECONDS = 15 * 60
WINDOW_MS = WINDOW_SECONDS * 1000
_LOCAL_LOCK = RLock()


class ThrottleUnavailable(RuntimeError):
    """The admission decision was not established safely."""


# One bounded key per identity/address; server time, no read-modify-write race.
# Reservations count towards the limit until the outcome is recorded or expires.
# A successful outcome clears completed failures, not other pending attempts.
REDIS_TRANSITION = """
if redis.replicate_commands then redis.replicate_commands() end
local now_parts = redis.call('TIME')
local now = tonumber(now_parts[1]) * 1000 + math.floor(tonumber(now_parts[2]) / 1000)
local op, token = ARGV[1], ARGV[2]
local limit, window = tonumber(ARGV[3]), tonumber(ARGV[4])
local raw = redis.call('GET', KEYS[1])
local state = {f=0, until_ms=0, pending={}}
if raw then
  if #raw > 4096 then return -2 end
  local ok, decoded = pcall(cjson.decode, raw)
  if not ok or type(decoded) ~= 'table' or type(decoded.pending) ~= 'table'
      or type(decoded.f) ~= 'number' or type(decoded.until_ms) ~= 'number'
      or decoded.f < 0 or decoded.f > limit or decoded.f ~= math.floor(decoded.f)
      or decoded.until_ms < 0 or decoded.until_ms > now + window then return -2 end
  state = decoded
end
if state.until_ms <= now then state.f=0; state.until_ms=0 end
local pending_count, stored_count = 0, 0
for id, deadline in pairs(state.pending) do
  stored_count = stored_count + 1
  if stored_count > limit or type(id) ~= 'string' or #id ~= 32
      or not string.match(id, '^[0-9a-f]+$') or type(deadline) ~= 'number'
      or deadline < 0 or deadline > now + window then return -2 end
  if deadline <= now then state.pending[id]=nil
  else pending_count=pending_count+1 end
end
if state.f + pending_count > limit then return -2 end
if op == 'admit' then
  if state.f + pending_count >= limit then return 0 end
  if state.pending[token] then return -2 end
  state.pending[token] = now + window
elseif op == 'failure' or op == 'success' then
  if not state.pending[token] then return -1 end
  state.pending[token] = nil
  if op == 'success' then state.f=0; state.until_ms=0
  else state.f=state.f+1; state.until_ms=now+window end
else return -2 end
local deadline = state.until_ms
for _, value in pairs(state.pending) do
  if value > deadline then deadline=value end
end
if deadline <= now then redis.call('DEL', KEYS[1])
else redis.call('SET', KEYS[1], cjson.encode(state), 'PX', math.ceil(deadline-now)) end
return 1
"""


@lru_cache(maxsize=4)
def _redis_client(url, debug):
    endpoint, tls = redis_connection_policy(url, debug=debug)
    return Redis.from_url(
        endpoint, socket_connect_timeout=1.0, socket_timeout=1.0,
        max_connections=8, retry=Retry(NoBackoff(), 0), decode_responses=True,
        **tls,
    )


class RedisThrottle:
    def __init__(self, client):
        self.client = client

    def transition(self, key, op, token):
        try:
            result = self.client.eval(REDIS_TRANSITION, 1, key, op, token, LIMIT, WINDOW_MS)
        except RedisError:
            raise ThrottleUnavailable("Login admission unavailable.") from None
        if result == 1:
            return True
        if result == 0 and op == "admit":
            return False
        raise ThrottleUnavailable("Login admission unavailable.")


class LocalThrottle:
    """Process-local fallback until shared rollout is explicitly authorized.

    Uses existing default Django cache only for its own namespace, never clears it.
    The lock is process-local and cannot qualify multiworker rate limiting.
    """

    def transition(self, key, op, token):
        try:
            with _LOCAL_LOCK:
                now = int(time.time() * 1000)
                state = cache.get(key) or {"f": 0, "until_ms": 0, "pending": {}}
                pending = {k: v for k, v in state["pending"].items() if v > now}
                f = state["f"] if state["until_ms"] > now else 0
                until = state["until_ms"] if f else 0
                if op == "admit":
                    if f + len(pending) >= LIMIT:
                        return False
                    pending[token] = now + WINDOW_MS
                elif op in {"success", "failure"} and token in pending:
                    del pending[token]
                    if op == "success":
                        f, until = 0, 0
                    else:
                        f, until = f + 1, now + WINDOW_MS
                else:
                    raise ThrottleUnavailable("Login admission unavailable.")
                deadline = max([until, *pending.values()])
                if deadline <= now:
                    cache.delete(key)
                else:
                    cache.set(key, {"f": f, "until_ms": until, "pending": pending},
                              timeout=math.ceil((deadline - now)/1000))
                return True
        except Exception:
            # Backend errors are fail-closed and never expose raw context.
            raise ThrottleUnavailable("Login admission unavailable.") from None


def throttle_key(meta, normalized_email):
    address = client_address(meta, getattr(settings, "AUTH_LOGIN_TRUSTED_PROXY_CIDRS", ()))
    digest = hmac.new(settings.SECRET_KEY.encode("utf-8"),
                      (normalized_email + "\0" + address).encode("utf-8"),
                      hashlib.sha256).hexdigest()
    namespace = "shared" if getattr(settings, "AUTH_LOGIN_THROTTLE_REDIS_ENABLED", False) else "local"
    return f"lumispixel:auth-login:v1:{settings.GALLERY_STORAGE_ENVIRONMENT}:{namespace}:{digest}"


def begin(meta, normalized_email):
    key = throttle_key(meta, normalized_email)
    if getattr(settings, "AUTH_LOGIN_THROTTLE_REDIS_ENABLED", False):
        try:
            backend = RedisThrottle(_redis_client(settings.AUTH_LOGIN_THROTTLE_REDIS_URL, settings.DEBUG))
        except (RedisError, ValueError, TypeError, RuntimeError):
            raise ThrottleUnavailable("Login admission unavailable.") from None
    else:
        backend = LocalThrottle()
    token = uuid.uuid4().hex
    if not backend.transition(key, "admit", token):
        return None
    return backend, key, token


def finish(reservation, *, successful):
    backend, key, token = reservation
    backend.transition(key, "success" if successful else "failure", token)

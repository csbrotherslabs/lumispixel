#!/usr/bin/env python3
"""Standalone Linux/HTTPS evidence collector. Python stdlib only; no Django or Celery."""
import argparse
import hashlib
import hmac
from http.client import HTTPException
import json
import os
import shutil
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

MAX_PENDING = 2000
MAX_AGE = 86400
MAX_OBJECT = 65536
MAX_ALERT_PENDING = 2000
MAX_ALERT_AGE = 86400
MAX_ALERT_BATCH = 5


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def https_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("HTTPS URL required")
    return url


def http(url, *, body=None, headers=None, limit=256):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(https_url(url), data=body, headers=headers or {})
    try:
        with opener.open(req, timeout=3) as response:
            return response.status, response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code, b""


def row(key, status, metrics=None, latency=None, reason=""):
    return {"key": key, "status": status, "latency_ms": latency,
            "metrics": metrics or {}, "reason": reason}


def probe_http(key, url, expected_hash=None):
    start = time.monotonic()
    try:
        status, body = http(url, limit=MAX_OBJECT if expected_hash else 256)
        latency = min(round((time.monotonic() - start)*1000), 120000)
        if status >= 500:
            return row(key, "unhealthy", latency=latency, reason="http_unavailable")
        if status != 200:
            return row(key, "unavailable", reason="unexpected_response")
        if expected_hash:
            valid = len(body) <= MAX_OBJECT and hmac.compare_digest(hashlib.sha256(body).hexdigest(), expected_hash)
        else:
            valid = len(body) <= 256 and json.loads(body) == {"status": "ok"}
        return row(key, "healthy", latency=latency) if valid else row(key, "unavailable", reason="unexpected_response")
    except (OSError, urllib.error.URLError, HTTPException):
        return row(key, "unhealthy", latency=min(round((time.monotonic()-start)*1000), 120000), reason="probe_failed")
    except (ValueError, UnicodeError):
        return row(key, "unavailable", reason="unexpected_response")


def cpu_counters():
    values = [int(v) for v in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    if len(values) != 8:
        raise ValueError("CPU counters incomplete")
    return sum(values), values[3]+values[4]


def net_counters(interface):
    if not interface or not all(c.isalnum() or c in "_.-" for c in interface) or interface in (".", "..", "lo"):
        raise ValueError("interface required")
    path = Path("/sys/class/net") / interface / "statistics"
    return int((path/"rx_bytes").read_text()), int((path/"tx_bytes").read_text())


def memory_metrics():
    fields = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            fields[key] = int(value.split()[0])*1024
    total, available = fields["MemTotal"], fields["MemAvailable"]
    if not 0 <= available <= total or total <= 0:
        raise ValueError("invalid memory counters")
    return {"total_bytes": total, "available_bytes": available}


def measure(key, fn):
    try:
        return row(key, "observed", fn())
    except (ValueError, OSError, KeyError, IndexError):
        return row(key, "unavailable", reason="collection_failed")


def host_readings():
    interface = os.environ.get("IW11_NETWORK_INTERFACE", "")
    try:
        cpu1 = cpu_counters()
    except (ValueError, OSError, IndexError):
        cpu1 = None
    try:
        net1 = net_counters(interface)
    except (ValueError, OSError):
        net1 = None
    started = time.monotonic()
    time.sleep(1)
    elapsed = time.monotonic()-started

    def cpu():
        total, idle = cpu_counters()
        if cpu1 is None:
            raise ValueError("missing baseline")
        delta, idle_delta = total-cpu1[0], idle-cpu1[1]
        if not 0 <= idle_delta <= delta or delta <= 0:
            raise ValueError("counter reset")
        return {"busy_basis_points": round(10000*(delta-idle_delta)/delta)}

    def network():
        current = net_counters(interface)
        if net1 is None or min(current[i]-net1[i] for i in (0, 1)) < 0 or elapsed <= 0:
            raise ValueError("counter reset")
        return dict(zip(("rx_bytes_per_second", "tx_bytes_per_second"),
                        (round((current[i]-net1[i])/elapsed) for i in (0, 1))))

    def disk():
        usage = shutil.disk_usage(os.environ.get("IW11_FILESYSTEM_PATH", "/"))
        return {"total_bytes": usage.total, "used_bytes": usage.used}

    result = [measure("platform.host_cpu", cpu), measure("platform.host_memory", memory_metrics),
              measure("platform.host_disk", disk), measure("platform.host_network", network)]
    try:
        process = subprocess.run(["systemctl", "is-active", "lumispixel-celery-beat.service"],
                                 capture_output=True, timeout=2, check=False)
        state = process.stdout.strip()
        result.append(row("platform.beat_process", "healthy") if process.returncode == 0 and state == b"active"
                      else row("platform.beat_process", "unhealthy", reason="probe_failed") if state in (b"inactive", b"failed")
                      else row("platform.beat_process", "unavailable", reason="collection_failed"))
    except (OSError, subprocess.TimeoutExpired):
        result.append(row("platform.beat_process", "unavailable", reason="collection_failed"))
    return result


def availability_readings(origin):
    result = [probe_http("platform.public_live", origin+"/health/live/"),
              probe_http("platform.public_ready", origin+"/health/ready/")]
    target, digest = os.environ.get("IW11_CDN_PROBE_URL", ""), os.environ.get("IW11_CDN_PROBE_SHA256", "")
    if target or digest:
        if not target or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid CDN probe configuration")
        result.append(probe_http("platform.cdn_delivery", https_url(target), digest))
    return result


def open_spool(path):
    db = sqlite3.connect(path, timeout=2)
    db.execute("CREATE TABLE IF NOT EXISTS pending (id TEXT PRIMARY KEY, observed INTEGER NOT NULL, body BLOB NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS notified (key TEXT PRIMARY KEY, status TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS rejected (singleton INTEGER PRIMARY KEY CHECK(singleton=1), count INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO rejected VALUES (1,0)")
    # Existing spools keep their acknowledged state and evidence. Seed only
    # unknown observation state on upgrade; never overwrite queued transitions.
    db.execute("CREATE TABLE IF NOT EXISTS alert_observed (key TEXT PRIMARY KEY, status TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS alert_pending "
               "(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, "
               "observed INTEGER NOT NULL, key TEXT NOT NULL, status TEXT NOT NULL, body BLOB NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS alert_stats "
               "(singleton INTEGER PRIMARY KEY CHECK(singleton=1), dropped INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO alert_stats VALUES (1,0)")
    db.execute("INSERT OR IGNORE INTO alert_observed SELECT key,status FROM notified")
    db.commit()
    return db


def _enqueue(db, environment, source, readings, observed):
    event_id = str(uuid4())
    body = json.dumps({"version": 1, "environment": environment, "source": source,
                       "event_id": event_id, "observed_at": observed, "readings": readings},
                      separators=(",", ":"), sort_keys=True).encode()
    expired = db.execute("DELETE FROM pending WHERE observed < ?", (observed-MAX_AGE,)).rowcount
    db.execute("INSERT INTO pending VALUES (?, ?, ?)", (event_id, observed, body))
    excess = db.execute("SELECT max(count(*)-?, 0) FROM pending", (MAX_PENDING,)).fetchone()[0]
    if excess:
        db.execute("DELETE FROM pending WHERE id IN (SELECT id FROM pending ORDER BY observed,id LIMIT ?)", (excess,))
    return expired + excess


def enqueue(db, environment, source, readings):
    with db:
        return _enqueue(db, environment, source, readings, int(time.time()))

def deliver(db, origin, source, secret):
    # Re-sign each retry; original observation time and event identity never change.
    all_delivered = True
    for event_id, body in db.execute("SELECT id,body FROM pending ORDER BY observed,id LIMIT 8").fetchall():
        sent = str(int(time.time()))
        sig = hmac.new(secret.encode(), source.encode()+b"\n"+sent.encode()+b"\n"+body, hashlib.sha256).hexdigest()
        try:
            status, content = http(origin+"/api/monitoring/v1/evidence/", body=body, headers={
                "Content-Type": "application/json", "X-IW11-Source": source,
                "X-IW11-Timestamp": sent, "X-IW11-Signature": sig})
            # Only explicit permanent protocol rejections are discarded; retain
            # auth/configuration errors and transient backpressure for retry.
            if status in (400,409,413,415):
                with db:
                    db.execute("UPDATE rejected SET count=count+1 WHERE singleton=1")
                    db.execute("DELETE FROM pending WHERE id=?", (event_id,))
                all_delivered = False
                continue
            if status != 200 or json.loads(content).get("status") not in ("accepted", "duplicate"):
                return False
        except (OSError, urllib.error.URLError, HTTPException, ValueError, AttributeError):
            return False
        with db:
            db.execute("DELETE FROM pending WHERE id=?", (event_id,))
    return all_delivered


def _queue_alerts(db, environment, readings, observed):
    """Commit each transition and its observation cursor atomically.

    Preserve the relay's original four-field JSON body. Stable event identity
    and observed time are conveyed in headers, not a new ingress schema.
    """
    expired = db.execute("DELETE FROM alert_pending WHERE observed < ?",
                         (observed-MAX_ALERT_AGE,)).rowcount
    for evidence in readings:
        key, status = evidence["key"], evidence["status"]
        previous = db.execute("SELECT status FROM alert_observed WHERE key=?", (key,)).fetchone()
        old = previous[0] if previous else None
        if old == status:
            continue
        if status not in ("healthy", "observed") or old not in (None, "healthy", "observed"):
            message = json.dumps({"environment": environment, "signal": key,
                                  "status": status, "previous_signal_state": old}).encode()
            db.execute("INSERT INTO alert_pending(id,observed,key,status,body) VALUES (?,?,?,?,?)",
                       (str(uuid4()), observed, key, status, message))
        elif not db.execute("SELECT 1 FROM alert_pending WHERE key=? LIMIT 1", (key,)).fetchone():
            # Benign baseline is not a notification. Retain legacy cursor
            # for safe upgrade and audit of acknowledged transitions.
            db.execute("INSERT INTO notified VALUES (?,?) ON CONFLICT(key) DO UPDATE SET status=excluded.status",
                       (key, status))
        db.execute("INSERT INTO alert_observed VALUES (?,?) ON CONFLICT(key) DO UPDATE SET status=excluded.status",
                   (key, status))
    excess = db.execute("SELECT max(count(*)-?,0) FROM alert_pending", (MAX_ALERT_PENDING,)).fetchone()[0]
    if excess:
        db.execute("DELETE FROM alert_pending WHERE seq IN "
                   "(SELECT seq FROM alert_pending ORDER BY seq LIMIT ?)", (excess,))
    dropped = expired + excess
    if dropped:
        db.execute("UPDATE alert_stats SET dropped=dropped+? WHERE singleton=1", (dropped,))
    return dropped


def deliver_alerts(db, webhook):
    blocked = set()
    ok = True
    # At most five relay calls per invocation, alongside eight evidence calls.
    # A failed transition cannot be overtaken by a later one for that signal.
    for seq, event_id, observed, key, status, body in db.execute(
            "SELECT seq,id,observed,key,status,body FROM alert_pending ORDER BY seq LIMIT ?",
            (MAX_ALERT_BATCH,)).fetchall():
        if key in blocked:
            continue
        try:
            code, _ = http(webhook, body=body, headers={
                "Content-Type": "application/json", "Idempotency-Key": event_id,
                "X-IW11-Observed-At": str(observed)})
            accepted = 200 <= code < 300
        except (OSError, urllib.error.URLError, HTTPException):
            accepted = False
        if not accepted:
            blocked.add(key)
            ok = False
            continue
        with db:
            db.execute("INSERT INTO notified VALUES (?,?) ON CONFLICT(key) DO UPDATE SET status=excluded.status",
                       (key, status))
            db.execute("DELETE FROM alert_pending WHERE seq=?", (seq,))
    # Relay ACK is not receipt by a human. A partial batch is not a drained
    # alert spool and therefore does not satisfy alert_delivery_ok.
    return ok and not db.execute("SELECT 1 FROM alert_pending LIMIT 1").fetchone()



def queue_alerts(db, environment, readings):
    with db:
        return _queue_alerts(db, environment, readings, int(time.time()))


def notify(db, webhook, environment, readings):
    dropped = queue_alerts(db, environment, readings)
    delivered = deliver_alerts(db, webhook)
    return delivered and not dropped

def alert_queue_state(db):
    pending, oldest = db.execute("SELECT count(*), min(observed) FROM alert_pending").fetchone()
    dropped = db.execute("SELECT dropped FROM alert_stats WHERE singleton=1").fetchone()[0]
    return {"alert_pending_count": pending, "alert_spool_drained": pending == 0,
            "oldest_alert_pending_age_seconds": max(0, int(time.time())-oldest) if oldest is not None else None,
            "alert_dropped_total": dropped}


def run_cycle(db, *, environment, source, origin, secret, webhook, heartbeat):
    """One independent sampling cycle; no Django, broker, or app DB dependency."""
    if environment not in ("dev", "prod") or source not in ("availability", "host"):
        raise ValueError("invalid collector scope")
    readings = availability_readings(origin) if source == "availability" else host_readings()
    observed = int(time.time())
    # Persist evidence and its independent alert transitions together before
    # any relay/network attempt. A crash cannot commit only one side.
    with db:
        dropped = _enqueue(db, environment, source, readings, observed)
        alert_dropped = _queue_alerts(db, environment, readings, observed)
    notified = deliver_alerts(db, webhook) and not alert_dropped
    alert_state = alert_queue_state(db)
    delivered = deliver(db, origin, source, secret)
    # Dead-man service is independent; completion of sampling != platform health.
    try:
        code, _ = http(heartbeat, body=b'{"status":"sampled"}', headers={"Content-Type":"application/json"})
        heartbeat_ok = 200 <= code < 300
    except (OSError, urllib.error.URLError, HTTPException):
        heartbeat_ok = False
    rejected = db.execute("SELECT count FROM rejected WHERE singleton=1").fetchone()[0]
    pending, oldest = db.execute("SELECT count(*), min(observed) FROM pending").fetchone()
    return {"source": source, "sampled": len(readings), "dropped": dropped,
            "permanently_rejected_total": rejected,
            **alert_state, "alert_dropped": alert_dropped,
            "alert_delivery_ok": notified, "evidence_delivery_ok": delivered,
            "heartbeat_ok": heartbeat_ok, "pending_count": pending,
            "spool_drained": pending == 0,
            "oldest_pending_age_seconds": max(0, int(time.time()) - oldest) if oldest is not None else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=("availability", "host"), required=True)
    args = parser.parse_args()
    os.umask(0o077)
    environment = os.environ["IW11_ENVIRONMENT"]
    if environment not in ("dev", "prod"):
        raise ValueError("invalid environment")
    origin = https_url(os.environ["IW11_PUBLIC_ORIGIN"]).rstrip("/")
    parsed = urlsplit(origin)
    if parsed.path or parsed.query:
        raise ValueError("origin must not contain path or query")
    secret = os.environ["IW11_SIGNING_SECRET"]
    if len(secret.encode()) < 32:
        raise ValueError("invalid signing credential")
    webhook = https_url(os.environ["IW11_INDEPENDENT_ALERT_WEBHOOK"])
    heartbeat = https_url(os.environ["IW11_INDEPENDENT_HEARTBEAT_URL"])
    if any(urlsplit(url).hostname == parsed.hostname for url in (webhook, heartbeat)):
        raise ValueError("independent endpoints must not use the monitored origin")
    directory = Path(os.environ["IW11_SPOOL_DIRECTORY"])
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # One collector process per source/environment, enforced on Linux.
    import fcntl
    with (directory/f"{environment}-{args.source}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = open_spool(directory/f"{environment}-{args.source}.sqlite3")
        try:
            result = run_cycle(db, environment=environment, source=args.source,
                               origin=origin, secret=secret, webhook=webhook, heartbeat=heartbeat)
            print(json.dumps(result))
            return 0 if (result["alert_delivery_ok"] and result["evidence_delivery_ok"]
                         and result["heartbeat_ok"] and not result["dropped"]) else 1
        finally:
            db.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        # Do not expose webhook URLs, secrets, system paths or provider responses.
        print("IW11 collector execution failed")
        raise SystemExit(1)

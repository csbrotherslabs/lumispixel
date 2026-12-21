"""Explicit disposable loopback HTTPS relay/ingress/heartbeat acceptance.

Requires OpenSSL on PATH. No deployed destinations, Django, or credentials.
"""
import hashlib
import hmac
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from scripts import iw11_independent_monitor as collector


class LocalTransportAcceptance(unittest.TestCase):
    def test_real_https_outage_recovery_and_idempotent_retry(self):
        openssl=shutil.which("openssl")
        self.assertIsNotNone(openssl,"OpenSSL required for explicit local TLS acceptance")
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);cert=root/"cert.pem";key=root/"key.pem"
            subprocess.run([openssl,"req","-x509","-newkey","rsa:2048","-nodes",
                "-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=localhost",
                "-addext","subjectAltName=IP:127.0.0.1"],check=True,timeout=20,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert,key)
            seen_alerts=[]; seen_evidence=[]; beats=[]
            state={"health":503,"relay":503,"ingress":503}
            secret="local-synthetic-monitor-key"

            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*args):
                    pass
                def respond(self,status,body=b""):
                    self.send_response(status)
                    self.send_header("Content-Length",str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                def do_GET(self):
                    if self.path in ("/health/live/","/health/ready/"):
                        code=state["health"]
                        self.respond(code,b'{"status":"ok"}' if code==200 else b"")
                    elif self.path=="/redirect":
                        self.send_response(302)
                        self.send_header("Location","/health/live/")
                        self.send_header("Content-Length","0")
                        self.end_headers()
                    else:
                        self.respond(404)
                def do_POST(self):
                    body=self.rfile.read(int(self.headers["Content-Length"]))
                    if self.path=="/relay":
                        seen_alerts.append((self.headers["Idempotency-Key"],
                                           self.headers["X-IW11-Observed-At"],body))
                        self.respond(state["relay"])
                    elif self.path=="/api/monitoring/v1/evidence/":
                        stamp=self.headers["X-IW11-Timestamp"]
                        signature=hmac.new(secret.encode(),b"availability\n"+stamp.encode()+b"\n"+body,
                                           hashlib.sha256).hexdigest()
                        seen_evidence.append((body,hmac.compare_digest(signature,self.headers["X-IW11-Signature"])))
                        self.respond(state["ingress"],b'{"status":"accepted"}')
                    elif self.path=="/heartbeat":
                        beats.append(body)
                        self.respond(200)
                    else:
                        self.respond(404)

            server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
            server.socket=context.wrap_socket(server.socket,server_side=True)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            origin=f"https://127.0.0.1:{server.server_port}"
            db=collector.open_spool(root/"spool.sqlite3")
            try:
                # Trust only this ephemeral test certificate; never change
                # collector TLS verification or use a deployment trust store.
                with patch.dict(os.environ,{"SSL_CERT_FILE":str(cert),
                    "IW11_CDN_PROBE_URL":"","IW11_CDN_PROBE_SHA256":""}):
                    def cycle(stamp):
                        with patch.object(collector.time,"time",return_value=stamp):
                            return collector.run_cycle(db,environment="dev",source="availability",
                                origin=origin,secret=secret,webhook=origin+"/relay",heartbeat=origin+"/heartbeat")
                    first=cycle(1000)
                    self.assertEqual(first["alert_pending_count"],2)
                    self.assertEqual(first["pending_count"],1)
                    self.assertTrue(first["heartbeat_ok"])
                    db.close()
                    db=collector.open_spool(root/"spool.sqlite3")
                    state.update(health=200,relay=200,ingress=200)
                    second=cycle(1060)
                    self.assertTrue(second["alert_spool_drained"])
                    self.assertTrue(second["spool_drained"])
                    self.assertEqual(seen_alerts[:2],seen_alerts[2:4])
                    self.assertEqual([json.loads(row[2])["status"] for row in seen_alerts[2:]],
                                     ["unhealthy","unhealthy","healthy","healthy"])
                    self.assertEqual(seen_evidence[0][0],seen_evidence[1][0])
                    self.assertTrue(all(valid for _,valid in seen_evidence))
                    self.assertEqual(beats,[b'{"status":"sampled"}']*2)
                    self.assertEqual(collector.http(origin+"/redirect")[0],302)
                # Explicitly untrusted CA: use the standard context with an
                # empty trust store, no insecure verification overrides.
                untrusted=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                with patch("ssl._create_default_https_context",return_value=untrusted):
                    self.assertEqual(collector.probe_http("platform.public_live",origin+"/health/live/")["status"],"unhealthy")
            finally:
                db.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

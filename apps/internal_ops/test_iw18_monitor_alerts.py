"""Independent durable relay validation; no network or Django needed."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import iw11_independent_monitor as collector

READ = "platform.public_ready"
LIVE = "platform.public_live"
RELAY = "https://relay.example.invalid"
ORIGIN = "https://app.example.invalid"
BEAT = "https://heartbeat.example.invalid"


class DurableAlertTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/"spool.sqlite3"
        self.db = collector.open_spool(self.path)
        self.addCleanup(lambda: self.db.close())

    def queue(self, stamp, *rows):
        with patch.object(collector.time, "time", return_value=stamp):
            return collector.queue_alerts(self.db, "dev", rows)

    def reopen(self):
        self.db.close()
        self.db = collector.open_spool(self.path)

    def test_recovery_before_relay_ack_preserves_both_transitions(self):
        self.queue(100, collector.row(READ,"healthy"))
        self.queue(160, collector.row(READ,"unhealthy"))
        with patch.object(collector,"http",return_value=(503,b"")):
            self.assertFalse(collector.deliver_alerts(self.db,RELAY))
        self.reopen()
        self.queue(220,collector.row(READ,"healthy"))
        self.queue(280,collector.row(READ,"healthy"))
        with patch.object(collector,"http",return_value=(200,b"")) as send:
            self.assertTrue(collector.deliver_alerts(self.db,RELAY))
        bodies=[json.loads(c.kwargs["body"]) for c in send.call_args_list]
        self.assertEqual([b["status"] for b in bodies],["unhealthy","healthy"])
        self.assertEqual([b["previous_signal_state"] for b in bodies],["healthy","unhealthy"])
        self.assertEqual([c.kwargs["headers"]["X-IW11-Observed-At"] for c in send.call_args_list],["160","220"])
        self.assertTrue(collector.alert_queue_state(self.db)["alert_spool_drained"])

    def test_lost_ack_replays_same_bytes_and_id(self):
        self.queue(100,collector.row(READ,"unhealthy"))
        with patch.object(collector,"http",side_effect=OSError("lost acknowledgement")) as first:
            self.assertFalse(collector.deliver_alerts(self.db,RELAY))
        self.reopen()
        with patch.object(collector,"http",return_value=(204,b"")) as again:
            self.assertTrue(collector.deliver_alerts(self.db,RELAY))
        self.assertEqual(first.call_args,again.call_args)
        self.assertIn("Idempotency-Key",first.call_args.kwargs["headers"])

    def test_failed_signal_cannot_be_overtaken_but_other_signal_can_progress(self):
        self.queue(100,collector.row(READ,"unhealthy"),collector.row(LIVE,"unhealthy"))
        self.queue(160,collector.row(READ,"healthy"),collector.row(LIVE,"healthy"))
        sent=[]
        def relay(_,**kwargs):
            body=json.loads(kwargs["body"]);sent.append((body["signal"],body["status"]))
            return (503 if body["signal"]==READ else 200), b""
        with patch.object(collector,"http",side_effect=relay):
            self.assertFalse(collector.deliver_alerts(self.db,RELAY))
        self.assertEqual(sent,[(READ,"unhealthy"),(LIVE,"unhealthy"),(LIVE,"healthy")])
        self.assertEqual(collector.alert_queue_state(self.db)["alert_pending_count"],2)

    def test_expiry_overflow_and_age_counted(self):
        with patch.object(collector,"MAX_ALERT_PENDING",2),patch.object(collector,"MAX_ALERT_AGE",100):
            self.queue(100,collector.row(READ,"unhealthy"))
            self.queue(110,collector.row(READ,"healthy"))
            self.assertEqual(self.queue(120,collector.row(READ,"unhealthy")),1)
            with patch.object(collector.time,"time",return_value=150):
                state=collector.alert_queue_state(self.db)
            self.assertEqual((state["alert_pending_count"],state["oldest_alert_pending_age_seconds"],
                              state["alert_dropped_total"]),(2,40,1))
            self.assertEqual(self.queue(250,collector.row(READ,"unhealthy")),2)
            state=collector.alert_queue_state(self.db)
            self.assertEqual(state["alert_dropped_total"],3)
            self.assertIsNone(state["oldest_alert_pending_age_seconds"])

    def test_bounded_batch_not_success_until_drained(self):
        for i in range(7):
            self.queue(100+i,collector.row(READ,"unhealthy" if i%2==0 else "healthy"))
        with patch.object(collector,"http",return_value=(200,b"")) as send:
            self.assertFalse(collector.deliver_alerts(self.db,RELAY))
            self.assertEqual(send.call_count,5)
            self.assertEqual(collector.alert_queue_state(self.db)["alert_pending_count"],2)
            self.assertTrue(collector.deliver_alerts(self.db,RELAY))
            self.assertEqual(send.call_count,7)

    def test_legacy_spool_upgrade_preserves_ack_state_and_evidence(self):
        path=self.path.parent/"legacy.sqlite3"
        with sqlite3.connect(path) as old:
            old.execute("CREATE TABLE notified (key TEXT PRIMARY KEY,status TEXT NOT NULL)")
            old.execute("INSERT INTO notified VALUES (?,?)",(READ,"unhealthy"))
            old.execute("CREATE TABLE pending (id TEXT PRIMARY KEY, observed INTEGER NOT NULL, body BLOB NOT NULL)")
            old.execute("INSERT INTO pending VALUES (?,?,?)",("legacy",100,b"original"))
        old.close()
        upgraded=collector.open_spool(path)
        self.addCleanup(upgraded.close)
        with patch.object(collector.time,"time",return_value=160):
            self.assertEqual(collector.queue_alerts(upgraded,"dev",[collector.row(READ,"unhealthy")]),0)
            self.assertTrue(collector.alert_queue_state(upgraded)["alert_spool_drained"])
            collector.queue_alerts(upgraded,"dev",[collector.row(READ,"healthy")])
        self.assertEqual(upgraded.execute("SELECT body FROM pending").fetchone()[0],b"original")
        with patch.object(collector,"http",return_value=(200,b"")) as send:
            self.assertTrue(collector.deliver_alerts(upgraded,RELAY))
        self.assertEqual(json.loads(send.call_args.kwargs["body"])["previous_signal_state"],"unhealthy")

    def test_evidence_and_alert_transition_rollback_together(self):
        with patch.object(collector,"availability_readings",return_value=[collector.row(READ,"unhealthy")]), \
             patch.object(collector,"_queue_alerts",side_effect=sqlite3.OperationalError("synthetic failure")), \
             patch.object(collector,"http") as network:
            with self.assertRaises(sqlite3.OperationalError):
                collector.run_cycle(self.db,environment="dev",source="availability",
                     origin=ORIGIN,secret="synthetic",webhook=RELAY,heartbeat=BEAT)
        network.assert_not_called()
        self.assertEqual(self.db.execute("SELECT count(*) FROM pending").fetchone()[0],0)
        self.assertTrue(collector.alert_queue_state(self.db)["alert_spool_drained"])

    def test_cycle_retains_alerts_and_heartbeat_reports_sampling_only(self):
        calls=[]
        def send(url,**kwargs):
            calls.append(url)
            if url==RELAY:
                return 429,b""
            if url==BEAT:
                self.assertEqual(kwargs["body"],b'{"status":"sampled"}')
                return 200,b""
            return 200,b'{"status":"accepted"}'
        with patch.object(collector,"availability_readings",return_value=[collector.row(READ,"unhealthy")]), \
             patch.object(collector,"http",side_effect=send):
            result=collector.run_cycle(self.db,environment="dev",source="availability",
                       origin=ORIGIN,secret="synthetic",webhook=RELAY,heartbeat=BEAT)
        self.assertFalse(result["alert_delivery_ok"])
        self.assertFalse(result["alert_spool_drained"])
        self.assertEqual(result["alert_pending_count"],1)
        self.assertTrue(result["heartbeat_ok"])
        self.assertTrue(result["spool_drained"])
        self.assertEqual(calls,[RELAY,ORIGIN+"/api/monitoring/v1/evidence/",BEAT])

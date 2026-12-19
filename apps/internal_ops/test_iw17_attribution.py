"""Fast checks for paired diagnostics and capacity evidence (no Django/network)."""
import unittest
from contextlib import contextmanager

from .iw17_attribution import (PhaseSample, capacity_disposition, decode_timing,
    encode_timing, measure_response, phase_summary)
from .iw17_workload import Operation, PROFILES, Stage, run_stage


def values(application=100_000):
    return {"application_us": application, "thread_cpu_us": 10_000,
            "sql_execute_us": 5_000, "connect_us": 2_000,
            "queries": 7, "connections": 1}


class FakeDB:
    def connect(self):
        return "connected"

    @contextmanager
    def execute_wrapper(self, wrapper):
        self.wrapper = wrapper
        try:
            yield
        finally:
            del self.wrapper


class AttributionTests(unittest.TestCase):
    def test_profile_repeats_exact_original_ramp(self):
        self.assertEqual(PROFILES["attribution"], PROFILES["smoke"])
        self.assertEqual(PROFILES["attribution"][3].workers, 12)

    def test_protocol_is_fixed_numeric_and_bounded(self):
        self.assertEqual(decode_timing(encode_timing(values())), values())
        for invalid in (None, "", "1,2,3,4,5", "1,2,3,4,5,6,7", "a,2,3,4,5,6",
                        "-1,2,3,4,5,6", "1,2,100,0,0,0",
                        "1,2,0,0,100001,0", "9"*80, "１２,2,3,4,5,6"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                decode_timing(invalid)

    def test_connect_and_queries_are_counted_without_retaining_arguments(self):
        db = FakeDB()
        def operation():
            self.assertEqual(db.connect(), "connected")
            self.assertEqual(db.wrapper(lambda *_: "ok", "sensitive SQL", ["private"], False, {}), "ok")
            return "response"
        response, info = measure_response(db, operation)
        self.assertEqual(response, "response")
        self.assertEqual(info["connections"], 1)
        self.assertEqual(info["queries"], 1)
        self.assertEqual(decode_timing(encode_timing(info)), info)
        self.assertNotIn("sensitive", repr(info))
        self.assertNotIn("connect", vars(db))
        self.assertNotIn("wrapper", vars(db))

    def test_failure_restores_thread_local_method_and_wrapper(self):
        db = FakeDB()
        original = lambda: "custom"
        db.connect = original
        with self.assertRaises(RuntimeError):
            measure_response(db, lambda: (_ for _ in ()).throw(RuntimeError("synthetic")))
        self.assertIs(db.connect, original)
        self.assertNotIn("wrapper", vars(db))

    def test_slowest_tail_is_paired_by_client_total_not_component_percentile(self):
        samples = [PhaseSample("admin", "reporting", 120, 10, 110, 100, values()) for _ in range(19)]
        samples.append(PhaseSample("admin", "reporting", 400, 20, 390, 200, values(300_000)))
        summary = phase_summary(samples)[0]
        self.assertEqual(summary["samples"], 20)
        self.assertEqual(summary["tail_samples"], 1)
        self.assertEqual(summary["phases"]["client_total_ms"]["p95"], 120)
        self.assertEqual(summary["phases"]["application_ms"]["slowest_5pct_median"], 300)
        self.assertEqual(summary["phases"]["body_read_ms"]["slowest_5pct_median"], 10)
        denied = PhaseSample("support", "reporting", 100, 5, 90, 50, values(50_000))
        self.assertEqual(len(phase_summary(samples + [denied])), 2)

    def test_bad_phase_is_not_silently_dropped(self):
        for sample in (PhaseSample("admin", "route", 100, 50, 40, 1, values()),
                       PhaseSample("admin", "route", 100, 5, 90, 5*1024*1024, values())):
            with self.assertRaises(ValueError):
                phase_summary([sample])

    def test_disposition_does_not_certify_incomplete_or_failed_measurements(self):
        def stage(**kw):
            return {"stage": "baseline", "state": "measured", "attempted": 40,
                    "unexpected": 0, "headroom_stop": False, "budget_complete": True,
                    "observed_budget_breaches": [], **kw}
        def classify(row):
            return capacity_disposition([row], ["baseline"])["status"]
        self.assertEqual(classify(stage()), "within_observed_budgets")
        self.assertEqual(classify(stage(budget_complete=False)), "incomplete")
        self.assertEqual(classify(stage(requested_seconds=120, duration_reached=False)), "incomplete")
        self.assertEqual(classify(stage(state="not_attempted_after_stop")), "incomplete")
        self.assertEqual(classify(stage(observed_budget_breaches=["admin/reporting"])), "budget_breach")
        self.assertEqual(classify(stage(unexpected=1)), "failed")
        self.assertEqual(classify(stage(phase_coverage_complete=False)), "failed")
        self.assertEqual(classify(stage(report_admission_unique=False)), "failed")
        with self.assertRaises(ValueError):
            capacity_disposition([], ["baseline"])


    def test_wait_categories_are_sample_counts_not_duration(self):
        def snapshot():
            return {"cluster_max_connections": 100, "superuser_reserved_connections": 3,
                    "reserved_connections": 0, "cluster_client_backends": 2,
                    "test_database_client_backends": 2, "test_database_active_backends": 1,
                    "active_wait_categories": {"lock": 1, "active_no_reported_wait": 2}}
        result = run_stage(Stage("sample", 1, 1), (Operation("admin", "reporting", 200),),
                           lambda *_: "ok", snapshot)
        self.assertGreaterEqual(result["wait_snapshots"], 1)
        self.assertEqual(result["active_wait_backend_samples"]["lock"], result["wait_snapshots"])
        self.assertEqual(result["active_wait_backend_samples"]["active_no_reported_wait"],
                         2 * result["wait_snapshots"])

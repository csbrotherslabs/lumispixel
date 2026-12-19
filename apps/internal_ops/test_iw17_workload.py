import unittest
from .iw17_workload import (
    Operation, PROFILES, Stage, available_slots, connection_timing_summary, permitted,
    run_stage, stage_summary, workload,
)


def snapshot():
    return {"cluster_max_connections": 25, "superuser_reserved_connections": 3,
            "reserved_connections": 0, "cluster_client_backends": 2,
            "test_database_client_backends": 2, "test_database_active_backends": 1}


class WorkloadTests(unittest.TestCase):
    def test_connection_budget_reserves_headroom(self):
        self.assertEqual(available_slots(snapshot()), 20)
        self.assertTrue(permitted(16, snapshot()))
        self.assertFalse(permitted(17, snapshot()))

    def test_qualification_has_bounded_complete_sample_plan(self):
        qualification, endurance = PROFILES["qualification"]
        self.assertEqual(qualification.workers * qualification.rounds, 20)
        self.assertEqual((qualification.workers, qualification.seconds), (2, 0))
        self.assertEqual((endurance.workers, endurance.seconds), (2, 120))
        self.assertLessEqual(endurance.rounds, 500)

    def test_fixed_mix(self):
        names = ["command_center", "ai_overview", "email_operations", "employee_directory",
                 "approvals", "reporting", "customer_directory", "support_directory",
                 "automation_center", "billing_overview", "growth"]
        mix = workload([(name, None) for name in names])
        self.assertEqual({op.scenario for op in mix if op.role == "admin"}, set(names))
        self.assertEqual(sum(op.expected == 403 for op in mix), 3)
        self.assertEqual(sum(op.role == "support" and op.expected == 200 for op in mix), 6)
        with self.assertRaises(ValueError):
            workload([(name, None) for name in names + names])

    def test_quantiles_and_expected_denials(self):
        allowed, denied = Operation("admin", "route", 200, 10), Operation("support", "route", 403)
        result = stage_summary([(allowed, i, "ok") for i in range(1, 21)] +
                               [(denied, 2, "ok"), (denied, 3, "unexpected_status")], 2)
        self.assertEqual(result["unexpected"], 1)
        self.assertEqual(result["expected_outcomes_per_second"], 10.5)
        row = result["operations"][0]
        self.assertEqual((row["p50_ms"], row["p95_ms"], row["p99_ms"]), (10.5, 19, 20))
        self.assertEqual(row["budget_observation"], "exceeded")

    def test_connect_timing_is_separate_and_validated(self):
        self.assertEqual(connection_timing_summary([]), {"samples": 0})
        summary = connection_timing_summary([1, 2, 3, 4])
        self.assertEqual(summary, {"samples": 4, "p50_ms": 2.5, "p95_ms": 4,
                                   "p99_ms": 4, "max_ms": 4})
        with self.assertRaises(ValueError):
            connection_timing_summary([float("nan")])

    def test_fixed_rounds_complete_per_worker(self):
        ops = (Operation("admin", "a", 200), Operation("support", "a", 403))
        result = run_stage(Stage("rounds", 3, 2), ops, lambda *_: "ok", snapshot)
        self.assertEqual(result["attempted"], 12)
        self.assertEqual(result["unexpected"], 0)
        self.assertEqual(result["operations"][0]["attempted"], 6)
        self.assertFalse(result["duration_reached"])

    def test_fails_closed_on_error_and_headroom(self):
        ops = (Operation("admin", "a", 200),)
        result = run_stage(Stage("error", 1, 8), ops, lambda *_: "unexpected_status", snapshot)
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(result["unexpected"], 1)
        skipped = run_stage(Stage("blocked", 32, 1), ops, lambda *_: self.fail("request"), snapshot)
        self.assertEqual(skipped["state"], "insufficient_headroom")

    def test_exception_redacted_and_stage_bounds(self):
        def fail(*_):
            raise RuntimeError("sensitive")
        ops = (Operation("admin", "a", 200),)
        result = run_stage(Stage("error", 1, 1), ops, fail, snapshot)
        self.assertEqual(result["outcomes"], {"transport_or_request_error": 1})
        self.assertNotIn("sensitive", repr(result))
        with self.assertRaises(ValueError):
            run_stage(Stage("invalid", 33, 1), ops, fail, snapshot)

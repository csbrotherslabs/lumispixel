import unittest

from .iw18_capacity_plan import ConnectionPlan, login_redis_slots, web_slots
from .iw17_workload import PROFILES


class CapacityPlanTests(unittest.TestCase):
    def test_profile_sample_coverage_and_order(self):
        stages = PROFILES["iw18_multiprocess"]
        self.assertEqual([s.workers for s in stages], [1, 2, 4, 8, 12, 12, 2])
        self.assertEqual(stages[-2].seconds, 120)
        self.assertTrue(all(s.workers*s.rounds >= 20 for s in stages))
        self.assertEqual(stages[-1].name, "recovery")

    def test_web_and_login_pool_are_distinct(self):
        self.assertEqual(web_slots(2, 4, 2), 16)
        self.assertEqual(login_redis_slots(2, 4, shared_enabled=True), 64)
        self.assertEqual(login_redis_slots(2, 4, shared_enabled=False), 0)

    def test_actual_restart_overlap_can_exceed_capacity(self):
        self.assertTrue(ConnectionPlan(25, 3, 8, 0, 5, 4).evaluate()["within_planned_headroom"])
        self.assertFalse(ConnectionPlan(25, 3, 8, 8, 5, 4).evaluate()["within_planned_headroom"])

    def test_exact_headroom_is_accepted(self):
        self.assertEqual(ConnectionPlan(25, 3, 8, 4, 6, 4).evaluate(),
                         {"available_after_overlap": 4, "required_free": 4,
                          "within_planned_headroom": True})

    def test_invalid_or_unknown_counts_are_rejected(self):
        for value in (None, True, -1, 1.5, "8"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ConnectionPlan(25, 3, value, 0, 0, 4).evaluate()
        with self.assertRaises(ValueError):
            ConnectionPlan(25, 25, 0, 0, 0, 4).evaluate()
        with self.assertRaises(ValueError):
            login_redis_slots(1, 4, shared_enabled=None)

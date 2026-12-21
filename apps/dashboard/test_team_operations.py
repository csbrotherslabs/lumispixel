from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from django.test import SimpleTestCase
from apps.dashboard.team_operations import intersects, minutes_union, resources, working_windows


class TeamOperationsTests(SimpleTestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 2, 9, tzinfo=timezone.utc)
        self.end = self.start + timedelta(hours=8)

    def test_overlapping_blocked_time_is_not_double_counted(self):
        a = self.start
        self.assertEqual(minutes_union([(a, a + timedelta(hours=2)),
            (a + timedelta(hours=1), a + timedelta(hours=3))], (a, self.end)), 180)

    def test_adjacent_intervals_do_not_conflict(self):
        self.assertFalse(intersects((self.start, self.end), (self.end, self.end + timedelta(hours=1))))

    def test_empty_assignment_uses_owner(self):
        self.assertEqual(resources(SimpleNamespace(assigned_members=SimpleNamespace(all=lambda: []))), {None})

    def test_missing_hours_are_unknown(self):
        self.assertIsNone(working_windows(None, None, (self.start, self.end)))

    def test_member_timezone_and_working_days(self):
        member = SimpleNamespace(working_days=["wed"], working_hours_start=self.start.time(),
            working_hours_end=self.end.time(), time_zone="UTC")
        self.assertEqual(working_windows(member, None, (self.start, self.end)), [(self.start, self.end)])

    def test_directory_capacity_preserves_zero_and_unknown(self):
        from apps.dashboard.team_operations import directory_row_metrics
        base = {"status": "Unavailable", "utilization": None, "available_hours": 0}
        self.assertEqual(directory_row_metrics(base)["capacity_label"], "No working capacity")
        self.assertEqual(directory_row_metrics(dict(base, available_hours=None))["capacity_label"], "Not configured")
        self.assertEqual(directory_row_metrics(dict(base, utilization=0))["capacity_label"], "0%")

    def test_inactive_directory_resource_has_no_assignment(self):
        from apps.dashboard.team_operations import directory_row_metrics
        row = directory_row_metrics(None)
        self.assertIsNone(row["assignment_id"])
        self.assertEqual(row["capacity_label"], "Not applicable")

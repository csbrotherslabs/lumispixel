"""Fast, discoverable measurement contract tests; no database or timing budgets."""
from contextlib import contextmanager
from unittest import TestCase

from .iw17_performance_metrics import QueryMeasurement, observe, percentile, plan_summary, summarize


class PerformanceMeasurementTests(TestCase):
    def test_nearest_rank_and_median(self):
        samples = [{"wall_ms": n, "process_cpu_ms": n / 2,
                    "sql_execute_ms": n / 3, "queries": n} for n in range(1, 21)]
        summary = summarize(samples)
        self.assertEqual(summary["wall_ms_p50"], 10.5)
        self.assertEqual(summary["wall_ms_p95"], 19)
        self.assertEqual(summary["wall_ms_p99"], 20)
        self.assertEqual(summary["queries_max"], 20)

    def test_missing_and_nonfinite_samples_fail_closed(self):
        for values in ([], [-1], [float("nan")], [float("inf")]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                percentile(values, .95)
        with self.assertRaises(ValueError):
            summarize([])

    def test_query_wrapper_preserves_arguments_and_result_without_retaining_sql(self):
        measurement = QueryMeasurement()
        marker = object()
        def execute(sql, params, many, context):
            self.assertEqual((sql, params, many, context), ("private SQL", ("private value",), False, marker))
            return marker
        self.assertIs(measurement(execute, "private SQL", ("private value",), False, marker), marker)
        self.assertEqual(measurement.calls, 1)
        self.assertGreaterEqual(measurement.elapsed_ms, 0)
        self.assertEqual(set(vars(measurement)), {"calls", "elapsed_ms"})

    def test_query_error_propagates(self):
        measurement = QueryMeasurement()
        def execute(*args):
            raise RuntimeError("synthetic failure")
        with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
            measurement(execute, "private SQL", None, False, {})
        self.assertEqual(measurement.calls, 1)

    def test_observe_keeps_operation_result_and_timings(self):
        class Connection:
            @contextmanager
            def execute_wrapper(self, wrapper):
                wrapper(lambda *args: None, "private SQL", None, False, {})
                yield
        row, sample = observe(Connection(), lambda: "success")
        self.assertEqual(row, "success")
        self.assertEqual(sample["queries"], 1)
        self.assertTrue(all(value >= 0 for value in sample.values()))

    def test_plan_sanitization_excludes_sql_predicates_and_literals(self):
        raw = [{"Planning Time": .2, "Execution Time": 1.3, "Query Text": "private SQL",
                "Plan": {"Node Type": "Limit", "Actual Rows": 50, "Output": ["private column"],
                         "Plans": [{"Node Type": "Index Scan", "Index Name": "sample_idx",
                                    "Index Cond": "private expression", "Shared Hit Blocks": 3}]}}]
        actual = plan_summary(raw)
        self.assertEqual(actual["nodes"][1], {"node_type": "Index Scan", "index_name": "sample_idx", "shared_hit_blocks": 3})
        self.assertNotIn("private", repr(actual))
        with self.assertRaises(ValueError):
            plan_summary([{"Plan": {"Node Type": "Limit"}}])

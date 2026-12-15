"""Focused financial presentation regressions; no additional ledger queries."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from .financial_presentation import history_presentation
from .templatetags.financial_display import allowance_display, money_display


class FinancialPresentationTests(SimpleTestCase):
    def test_allowance_formatting_and_zero_values(self):
        self.assertEqual(allowance_display(SimpleNamespace(limit_type="numeric", unit="bytes", value=5 * 1024**3)), "5 GB")
        self.assertEqual(allowance_display(SimpleNamespace(limit_type="numeric", unit="bytes", value=4 * 1024**4)), "4 TB")
        self.assertEqual(allowance_display(SimpleNamespace(limit_type="numeric", unit="actions", value=7500)), "7,500 actions")
        self.assertEqual(allowance_display(SimpleNamespace(limit_type="numeric", unit="bytes", value=0)), "0 B")
        self.assertEqual(money_display(Decimal("0")), "0.00")
        self.assertEqual(money_display(None), "Unavailable")
        self.assertEqual(money_display(Decimal("-1500.25")), "-1,500.25")

    def test_chart_preserves_missing_and_stale_gaps_and_measured_zero(self):
        def cell(value, status):
            return {"value": None if value is None else Decimal(value),
                    "status": status, "display": "Unavailable" if value is None else f"USD {value}"}
        cells = [cell("0", "measured"), cell("10", "measured"),
                 cell(None, "unavailable"), cell("12", "stale"), cell("20", "measured")]
        report = {"headers": ["Recorded cash"], "current": [cells[0], cells[2], cells[3]],
                  "summaries": [cells[2]], "daily": [
                      {"date": date(2026, 12, i + 1), "cells": [value]}
                      for i, value in reversed(list(enumerate(cells)))]}
        view = history_presentation(report)
        self.assertEqual(len(view["current_available"]), 2)
        self.assertEqual(len(view["current_unavailable"]), 1)
        self.assertEqual(len(view["summary_unavailable"]), 1)
        chart, = view["charts"]
        self.assertEqual(chart["coverage"], 3)
        self.assertEqual(chart["expected"], 5)
        self.assertEqual(len(chart["segments"]), 2)
        self.assertEqual(chart["minimum"], "USD 0")
        self.assertEqual(chart["latest"], "USD 20")
        self.assertEqual([point["date"].day for point in chart["points"]], [1, 2, 5])
        self.assertNotEqual(chart["points"][0]["x"], chart["points"][1]["x"])

    def test_no_observations_never_invents_chart_or_totals(self):
        missing = {"value": None, "status": "unavailable", "display": "Unavailable"}
        report = {"headers": ["Outstanding"], "current": [missing],
                  "summaries": [missing], "daily": [{"date": date(2026, 12, 1), "cells": [missing]}]}
        view = history_presentation(report)
        self.assertFalse(view["charts"])
        self.assertFalse(view["current_available"])
        self.assertFalse(view["has_daily_values"])

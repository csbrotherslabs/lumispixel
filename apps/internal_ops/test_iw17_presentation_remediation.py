"""Contract regression for request-local presentation work reductions."""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.template import Context, Template
from django.template.defaultfilters import date as template_date
from django.test import SimpleTestCase
from django.utils import translation

from .intelligence_dashboard import _format_trend_days
from .reporting import workspace


class TrendPresentationTests(SimpleTestCase):
    def test_shared_day_labels_match_template_filter_and_are_bounded_per_request(self):
        days = [date(2026, 1, 1)+timedelta(days=i) for i in range(90)]
        charts = [{"coverage": 1, "points": [{"day": day, "display": "0", "status": "measured"}
                                               for day in days]} for _ in range(4)]
        with translation.override("en"), patch(
                "apps.internal_ops.intelligence_dashboard.template_date", wraps=template_date) as format_day:
            _format_trend_days(charts)
            self.assertEqual(format_day.call_count, 180)
            original = Template('{% for p in points %}{{ p.day|date:"M j, Y" }}|{{ p.day|date:"M j" }};{% endfor %}')
            candidate = Template('{% for p in points %}{{ p.day_label }}|{{ p.day_short_label }};{% endfor %}')
            for chart in charts:
                context = Context({"points": chart["points"]})
                self.assertEqual(original.render(context), candidate.render(context))
        self.assertEqual(sum(len(chart["points"]) for chart in charts), 360)

    def test_missing_charts_retain_all_days_without_unused_short_formats(self):
        days = [date(2026, 2, 1), date(2026, 2, 2)]
        charts = [{"coverage": 0, "points": [{"day": day, "display": "Unavailable",
                    "status": "unavailable"} for day in days]} for _ in range(4)]
        with patch("apps.internal_ops.intelligence_dashboard.template_date", wraps=template_date) as fmt:
            _format_trend_days(charts)
            self.assertEqual(fmt.call_count, 2)
        for chart in charts:
            self.assertEqual([p["day"] for p in chart["points"]], days)
            self.assertEqual([p["status"] for p in chart["points"]], ["unavailable"]*2)
            self.assertTrue(all("day_short_label" not in p for p in chart["points"]))


class SelectedReportTrendTests(SimpleTestCase):
    @staticmethod
    def row(key, kind, value, status, start):
        return (key, key.title(), kind, start, "2026-01-04T00:00:00+00:00",
                value, status, "count", "", "", "1" if value else "", "1", "",
                "Synthetic source", "1", "test", "Definition")

    def document(self):
        rows = []
        for key, values in (("first", (("", "unavailable"), ("", "suppressed"))),
                            ("second", (("0", "measured"), ("10", "stale"))),
                            ("third", (("-3", "measured"), ("8", "measured")))):
            rows.append(self.row(key, "current", "", "unavailable", "2026-01-01"))
            rows.append(self.row(key, "previous", "", "unavailable", "2025-12-01"))
            rows.extend(self.row(key, "daily", value, status, f"2026-01-0{i+1}")
                        for i, (value,status) in enumerate(values))
        return {"rows": rows, "scope": "Authorized", "previous_start": "2025-12-01",
                "previous_end": "2026-01-01"}

    def test_default_selection_includes_measured_zero_without_projecting_hidden_series(self):
        doc = self.document()
        with patch.object(workspace, "snapshot", return_value=doc), patch.object(
            workspace, "_observation", wraps=workspace._observation) as observation:
            result = workspace._presentation(object(), None)
        chart = result["chart"]
        self.assertEqual(chart["key"], "second")
        self.assertEqual([p["number"] for p in chart["points"]], [Decimal(0), None])
        self.assertEqual(chart["measured"], 1)
        self.assertEqual(chart["plot"]["zeros"], [True, False])
        self.assertEqual([p["state"] for p in chart["points"]], ["measured", "stale"])
        self.assertEqual([c["key"] for c in chart["choices"]], ["first","second","third"])
        self.assertEqual(len(result["metrics"]), 3)
        calls = [call.args[0] for call in observation.call_args_list]
        self.assertEqual([row[0] for row in calls if row[2] == "daily"], ["second"]*2)

    def test_explicit_metric_preserves_states_and_signed_values(self):
        with patch.object(workspace, "snapshot", return_value=self.document()):
            chart = workspace._presentation(object(), "first")["chart"]
            self.assertFalse(chart["visual"])
            self.assertEqual([p["state"] for p in chart["points"]], ["unavailable", "suppressed"])
            self.assertEqual([p["display"] for p in chart["points"]], ["—", "—"])
            third = workspace._presentation(object(), "third")["chart"]
            self.assertEqual([p["number"] for p in third["points"]], [Decimal(-3), Decimal(8)])
            self.assertEqual(workspace._presentation(object(), "bogus")["chart"]["key"], "second")

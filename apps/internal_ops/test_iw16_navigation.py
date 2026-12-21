"""Pure registry and link contracts; database queries are prohibited here."""
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.urls import reverse

from .navigation import MODULES, navigation_groups, report_source_link, visible_modules
from .reporting.registry import REPORTS
from .urls import urlpatterns


class NavigationRegistryTests(SimpleTestCase):
    def test_route_coverage_unique_and_reversible(self):
        routes = [route for m in MODULES for route in (m.route, *m.routes)]
        self.assertEqual(len(routes), len(set(routes)))
        self.assertEqual(set(routes), {p.name for p in urlpatterns} - {"workspace_options"})
        access = dict.fromkeys((m.key for m in MODULES), True)
        for route in routes:
            with self.subTest(route=route):
                modules = visible_modules(access, route)
                self.assertEqual(sum(m["active"] for m in modules), 1)
        for m in visible_modules(access):
            self.assertTrue(reverse(m["url_name"]).startswith("/internal/"))

    def test_missing_unknown_or_non_boolean_grants_deny(self):
        self.assertEqual(visible_modules({}), ())
        self.assertEqual(visible_modules({"unknown": True, "system": "yes"}), ())
        modules = visible_modules({"dashboard": True, "customers": True}, "customer_detail")
        self.assertEqual([m["key"] for m in modules], ["dashboard", "customers"])
        self.assertTrue(modules[-1]["active"])
        self.assertEqual([g["label"] for g in navigation_groups(modules)], ["", "Operations"])
        self.assertEqual(visible_modules({"system": False}, "system"), ())

    def test_report_links_are_fixed_and_do_not_confer_access(self):
        for definition in REPORTS.values():
            self.assertIsNone(report_source_link({}, definition))
        self.assertIsNone(report_source_link({"dashboard": True}, SimpleNamespace(key="unknown")))
        self.assertIsNone(report_source_link({"reporting": True}, REPORTS["GR01"]))
        self.assertEqual(report_source_link({"growth": True}, REPORTS["GR01"]),
                         {"name": "Growth Intelligence", "url": reverse("internal_ops:growth")})

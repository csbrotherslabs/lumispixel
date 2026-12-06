"""Deterministic public diagnostics and source-budget contracts."""
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from apps.core.public_performance import PublicPerformanceMiddleware
from apps.core.templatetags.public_performance_tags import public_browser_diagnostics


class PublicPerformanceDiagnosticsTests(SimpleTestCase):
    def request(self, route="core:index", method="get"):
        request = getattr(RequestFactory(), method)("/?token=never-log-this")
        request.resolver_match = SimpleNamespace(view_name=route)
        return request

    @override_settings(PUBLIC_PERFORMANCE_TIMING=False, PUBLIC_PERFORMANCE_LOGGING=False)
    def test_disabled_path_does_not_measure_or_log(self):
        with patch("apps.core.public_performance.perf_counter") as clock:
            response = PublicPerformanceMiddleware(lambda r: HttpResponse("ok"))(self.request())
        clock.assert_not_called()
        self.assertNotIn("Server-Timing", response)

    @override_settings(PUBLIC_PERFORMANCE_TIMING=True, PUBLIC_PERFORMANCE_LOGGING=True,
                       PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=False)
    def test_allowlisted_timing_and_log_contain_only_fixed_fields(self):
        def view(request):
            response = HttpResponse("ok")
            response["Server-Timing"] = "upstream;dur=4"
            return response
        with self.assertLogs("lumispixel.public_performance", level="INFO") as logs:
            response = PublicPerformanceMiddleware(view)(self.request())
        self.assertRegex(response["Server-Timing"], r"^upstream;dur=4, app;dur=\d+\.\d{2}$")
        event = json.loads(logs.records[0].getMessage())
        self.assertEqual(set(event), {"event", "route", "status", "app_ms"})
        self.assertEqual(event["route"], "core:index")
        self.assertNotIn("never-log-this", logs.records[0].getMessage())

    @override_settings(PUBLIC_PERFORMANCE_TIMING=True, PUBLIC_PERFORMANCE_LOGGING=True,
                       PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=False)
    def test_private_post_and_streaming_responses_are_not_instrumented(self):
        for request, view in (
            (self.request("accounts:password-reset-confirm"), lambda r: HttpResponse("ok")),
            (self.request(method="post"), lambda r: HttpResponse("ok")),
            (self.request(), lambda r: StreamingHttpResponse(iter(["ok"]))),
        ):
            with self.subTest(route=request.resolver_match.view_name), self.assertNoLogs("lumispixel.public_performance"):
                response = PublicPerformanceMiddleware(view)(request)
                self.assertNotIn("Server-Timing", response)

    @override_settings(DEBUG=True, PUBLIC_PERFORMANCE_BROWSER_DEBUG=True)
    def test_browser_debug_route_gate(self):
        self.assertTrue(public_browser_diagnostics(self.request()))
        self.assertFalse(public_browser_diagnostics(self.request("accounts:password-reset-confirm")))
        with override_settings(DEBUG=False):
            self.assertFalse(public_browser_diagnostics(self.request()))
        with override_settings(PUBLIC_PERFORMANCE_BROWSER_DEBUG=False):
            self.assertFalse(public_browser_diagnostics(self.request()))


class DetailedPublicPerformanceTests(TestCase):
    @override_settings(PUBLIC_PERFORMANCE_TIMING=True, PUBLIC_PERFORMANCE_LOGGING=True,
                       PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=True, DEBUG=True)
    def test_detailed_metrics_are_aggregate_and_local_headers_only(self):
        from django.db import connection
        from apps.core.public_performance import public_phase
        request = RequestFactory().get("/?secret=do-not-log")
        request.resolver_match = SimpleNamespace(view_name="core:index")

        def view(request):
            with public_phase(request, "page_render"):
                with public_phase(request, "pricing"):
                    with public_phase(request, "pricing_read"):
                        with connection.cursor() as cursor:
                            cursor.execute("SELECT %s", ["private-value"])
                            cursor.fetchone()
                    with public_phase(request, "pricing_format"):
                        pass
            return HttpResponse("ok")
        with self.assertLogs("lumispixel.public_performance", level="INFO") as logs:
            response = PublicPerformanceMiddleware(view)(request)
        event = json.loads(logs.records[0].getMessage())
        self.assertEqual(event["db_queries"], 1)
        self.assertEqual(event["phases"]["pricing"]["db_queries"], 1)
        self.assertEqual(event["phases"]["page_render"]["db_queries"], 1)
        self.assertEqual(event["phases"]["pricing_read"]["db_queries"], 1)
        self.assertEqual(event["phases"]["pricing_format"]["db_queries"], 0)
        self.assertIn("pricing_read;dur=", response["Server-Timing"])
        self.assertIn("db-count;desc=\"1\"", response["Server-Timing"])
        self.assertNotIn("private-value", logs.records[0].getMessage())
        self.assertNotIn("do-not-log", logs.records[0].getMessage())
        self.assertFalse(hasattr(request, "_public_db_diagnostics"))
        with override_settings(DEBUG=False):
            with self.assertLogs("lumispixel.public_performance", level="INFO"):
                response = PublicPerformanceMiddleware(view)(request)
            self.assertRegex(response["Server-Timing"], r"^app;dur=\d+\.\d{2}$")

    @override_settings(PUBLIC_PERFORMANCE_TIMING=True, PUBLIC_PERFORMANCE_LOGGING=False,
                       PUBLIC_PERFORMANCE_DB_DIAGNOSTICS=True, DEBUG=True)
    def test_non_allowlisted_route_does_not_install_detailed_wrapper(self):
        request = RequestFactory().get("/admin/")
        request.resolver_match = SimpleNamespace(view_name="admin:index")
        def view(request):
            self.assertFalse(hasattr(request, "_public_db_diagnostics"))
            return HttpResponse("ok")
        response = PublicPerformanceMiddleware(view)(request)
        self.assertNotIn("Server-Timing", response)


class PublicResourceSourceBudgetTests(SimpleTestCase):
    def test_committed_public_css_bundles_match_ordered_sources(self):
        from scripts.build_public_css import stale_bundles
        self.assertEqual(stale_bundles(), [])

    def test_bundle_cascade_and_route_media_contracts(self):
        from scripts.build_public_css import BUNDLES
        root = Path(settings.BASE_DIR)
        self.assertEqual(BUNDLES["public_core.bundle.css"], (
            "public_fonts.css", "public_icons.css", "public_foundation.css"))
        self.assertEqual(BUNDLES["public_get_started.bundle.css"],
                         ("public_get_started.css",) + tuple(
                             source for source in BUNDLES["public_shell.bundle.css"]
                             if source != "public_marketing_mobile.css"))
        slim_shell = tuple(source for source in BUNDLES["public_shell.bundle.css"]
                           if source != "public_marketing_mobile.css")
        self.assertEqual(BUNDLES["public_catalog_shell.bundle.css"], slim_shell)
        self.assertEqual(BUNDLES["public_pricing.bundle.css"],
                         ("public_pricing_experience.css",) + slim_shell)
        self.assertNotIn("public_gallery_showroom.css", BUNDLES["public_home_mobile.bundle.css"])
        self.assertNotIn("homepage_mobile_premium.css", BUNDLES["public_home_desktop.bundle.css"])
        base = (root / "templates/base.html").read_text(encoding="utf-8")
        self.assertLess(base.index("public_core.bundle.css"), base.index("{% block extra_css %}"))
        self.assertLess(base.index("{% block extra_css %}"), base.index("public_account.bundle.css"))
        self.assertLess(base.index("public_account.bundle.css"), base.index("public_shell.bundle.css"))
        home = (root / "templates/index.html").read_text(encoding="utf-8")
        self.assertIn("public_home_mobile.bundle.css' %}\" media=\"not all and (min-width: 768px)\"", home)
        self.assertIn("public_home_desktop.bundle.css' %}\" media=\"(min-width: 768px)\"", home)
        self.assertIn("data-public-icons", base)
        extra_css = home.split("{% block extra_css %}", 1)[1].split("{% endblock %}", 1)[0]
        active, fallback = extra_css.split("<noscript>", 1)
        self.assertNotIn('<link rel="stylesheet"', active)
        self.assertEqual(active.count('<link rel="preload" as="style"'), 2)
        self.assertEqual(fallback.count('<link rel="stylesheet"'), 2)
        self.assertIn('link.setAttribute("blocking", "render")', active)
        self.assertIn('desktop.addEventListener("change"', active)
        self.assertIn('anchor.before(link)', active)
        loader = active.split('<script id="lpp-home-css-loader"', 1)[1].split("</script>", 1)[0]
        self.assertLessEqual(len(loader.encode("utf-8")), 3000)

    def test_get_started_has_single_initial_header_offset(self):
        root = Path(settings.BASE_DIR)
        shared = (root / "static/css/public_signup_action.css").read_text(encoding="utf-8")
        entry = (root / "static/css/public_get_started.css").read_text(encoding="utf-8")
        self.assertNotIn("body.get-started-page[data-lpp-public-shell]", shared)
        self.assertIn(".get-started-page.lpp-public #main-content { min-width:0; margin:0; padding:0; }", entry)
        self.assertIn("padding-top:calc(var(--lpp-nav-height,76px) + clamp(2rem,5vw,4rem));", entry)
        self.assertIn("padding-top:calc(var(--lpp-nav-height,68px) + 1.5rem);", entry)

    def test_public_icon_inventory_matches_css_without_runtime_cssom_parsing(self):
        root = Path(settings.BASE_DIR)
        css = (root / "static/css/public_icons.css").read_text(encoding="utf-8")
        script = (root / "static/js/public_lean_shell.js").read_text(encoding="utf-8")
        glyphs = re.findall(
            r"^html:not\(\[data-lpp-icon-fallback\]\) \.(bi-[\w-]+)::before\s*\{\s*--lpp-icon-shape:",
            css, re.MULTILINE,
        )
        inventory = script.split("const known = new Set([", 1)[1].split("]);", 1)[0]
        names = re.findall(r'"(bi-[\w-]+)"', inventory)
        self.assertTrue(glyphs)
        self.assertCountEqual(names, glyphs)
        self.assertEqual(len(names), len(set(names)))
        self.assertNotIn(".cssRules", script)
        self.assertIn('if (subsetReady && known.has(token)) return;', script)
        self.assertIn("inspectIcon(el);", script)
        self.assertIn("glyphSignature(previous) === glyphSignature(current)", script)

    def test_homepage_source_budgets(self):
        root = Path(settings.BASE_DIR)
        budget = json.loads((root / "config/public_performance_budgets.json").read_text(encoding="utf-8"))
        for group, spec in budget["source_groups"].items():
            with self.subTest(group=group):
                paths = spec["paths"]
                self.assertEqual(len(paths), len(set(paths)))
                total = sum((root / "static" / path).stat().st_size for path in paths)
                self.assertLessEqual(total, spec["max_bytes"], f"{group}: {total} source bytes")

    def test_homepage_script_inventory_cannot_silently_expand(self):
        root = Path(settings.BASE_DIR)
        budget = json.loads((root / "config/public_performance_budgets.json").read_text(encoding="utf-8"))
        paths = set(budget["source_groups"]["homepage_shared_js"]["paths"])
        paths.update(budget["source_groups"]["homepage_desktop_js"]["paths"])
        template = (root / "templates/index.html").read_text(encoding="utf-8")
        referenced = set(re.findall(r"static '((?:js/)[^']+\.js)'", template))
        self.assertTrue(referenced)
        self.assertFalse(referenced - paths, referenced - paths)


class LighthouseGuardrailTests(SimpleTestCase):
    def test_thresholds_and_baseline_regression(self):
        from scripts.check_public_lighthouse import evaluate
        budget = json.loads((Path(settings.BASE_DIR) / "config/public_performance_budgets.json").read_text())["lighthouse"]
        good = {"score": 0.95, "largest-contentful-paint": 1700,
                "total-blocking-time": 50, "cumulative-layout-shift": 0.02,
                "first-contentful-paint": 1000}
        self.assertEqual(evaluate(good, None, budget), [])
        self.assertTrue(evaluate(dict(good, score=0.5), None, budget))
        self.assertTrue(evaluate(dict(good, **{"largest-contentful-paint": 2200}), good, budget))
        self.assertTrue(evaluate(dict(good, **{"total-blocking-time": 250}), None, budget))

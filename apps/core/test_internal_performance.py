"""Focused contracts for the opt-in IP1 profiler; no database or network."""
import json
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from apps.core.internal_performance import InternalPerformanceMiddleware, route_label
from apps.core.public_performance import public_phase


@override_settings(DEBUG=True)
class InternalPerformanceTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_fixed_route_labels(self):
        cases = {
            "/photographer/workspace/": ("photographer_workspace:dashboard", "legacy"),
            "/photographer/workspace/studios/321/": ("photographer_workspace:dashboard", "scoped"),
            "/photographer/workspace/studios/321/galleries/456/": ("photographer_workspace:gallery_workspace", "scoped"),
            "/photographer/workspace/studios/321/settings/": ("photographer_workspace:settings", "scoped"),
            "/client/dashboard/": ("clients:dashboard", "direct"),
            "/internal/": ("internal_ops:dashboard", "direct"),
            "/galleries/access/synthetic-secret/": ("galleries:client_gallery_access", "direct"),
            "/galleries/access/synthetic-secret/?thumbnail_refresh=1": ("galleries:client_gallery_access", "thumbnail_refresh"),
            "/": None,
            "/photographer/workspace/studios/321/external/example/": None,
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(route_label(self.factory.get(path)), expected)

    def test_sanitized_event_and_response_unchanged(self):
        request = self.factory.get("/galleries/access/synthetic-secret/?private=never-log")
        response = HttpResponse("synthetic body")

        def downstream(req):
            with public_phase(req, "workspace_navigation"):
                pass
            return response

        with self.assertLogs("lumispixel.internal_performance", "INFO") as logged:
            result = InternalPerformanceMiddleware(downstream)(request)
        self.assertIs(result, response)
        self.assertNotIn("Server-Timing", result)
        self.assertFalse(hasattr(request, "_public_db_diagnostics"))
        line = logged.records[0].getMessage()
        self.assertNotIn("synthetic-secret", line)
        self.assertNotIn("never-log", line)
        self.assertNotIn("synthetic body", line)
        event = json.loads(line)
        self.assertEqual(event["route"], "galleries:client_gallery_access")
        self.assertEqual(event["db_queries"], 0)
        self.assertEqual(event["html_bytes"], len(response.content))
        self.assertIn("workspace_navigation", event["phases"])

    def test_gallery_tab_label_is_allowlisted(self):
        for tab, expected in (("photos", "photos"), ("sensitive-unknown-value", "other")):
            with self.subTest(tab=tab):
                request = self.factory.get("/photographer/workspace/studios/321/galleries/456/", {"tab": tab})
                with self.assertLogs("lumispixel.internal_performance", "INFO") as logged:
                    InternalPerformanceMiddleware(lambda req: HttpResponse("ok"))(request)
                line = logged.records[0].getMessage()
                self.assertEqual(json.loads(line)["tab"], expected)
                self.assertNotIn("sensitive-unknown-value", line)

    def test_post_and_public_routes_not_instrumented(self):
        def downstream(req):
            self.assertFalse(hasattr(req, "_public_db_diagnostics"))
            return HttpResponse()
        middleware = InternalPerformanceMiddleware(downstream)
        with self.assertNoLogs("lumispixel.internal_performance", "INFO"):
            middleware(self.factory.post("/internal/"))
            middleware(self.factory.get("/"))

    @override_settings(DEBUG=False)
    def test_disabled_without_debug(self):
        def downstream(req):
            self.assertFalse(hasattr(req, "_public_db_diagnostics"))
            return HttpResponse()
        with self.assertNoLogs("lumispixel.internal_performance", "INFO"):
            InternalPerformanceMiddleware(downstream)(self.factory.get("/internal/"))

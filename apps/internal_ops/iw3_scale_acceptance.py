"""Explicit local PostgreSQL scale gate; optional full enterprise-sized fixture."""
import os
from time import perf_counter

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .iw3_fixtures import seed_audits, seed_clients, seed_workspaces

User = get_user_model()


class InternalScaleAcceptanceTests(TestCase):
    def test_query_growth_and_bounded_pages_under_synthetic_load(self):
        self.assertEqual(connection.vendor, "postgresql")
        self.assertIn(connection.settings_dict["HOST"], ("127.0.0.1", "localhost", "::1"))
        self.assertTrue(connection.settings_dict["NAME"].startswith("test_"))
        full = os.getenv("IW3_SCALE_FULL") == "1"
        workspaces, customers, audits = (10000, 100000, 1000000) if full else (1000, 10000, 10000)
        admin = User.objects.create_superuser(email="iw3-scale-admin@example.invalid", password="test-pass-123")
        self.client.force_login(admin)
        seed_workspaces(0, 10)
        seed_audits(10)
        routes = {
            "customers": "customer_rows", "ai_operations": "workspace_rows", "storage_operations": "workspace_rows",
            "billing_operations": "subscriptions", "audit": "events",
        }

        def measure():
            counts = {}
            for route, key in routes.items():
                with CaptureQueriesContext(connection) as captured:
                    started = perf_counter()
                    response = self.client.get(reverse(f"internal_ops:{route}"))
                    elapsed = (perf_counter() - started)*1000
                self.assertEqual(response.status_code, 200)
                self.assertLessEqual(len(response.context[key]), 50)
                counts[route] = len(captured)
                print(f"IW3 scale route={route} queries={len(captured)} app_test_ms={elapsed:.2f}")
            return counts

        small = measure()
        seed_workspaces(10, workspaces-10)
        seed_clients(customers-workspaces)
        seed_audits(audits-10, start=10)
        print(f"IW3 synthetic dataset customers={customers} workspaces={workspaces} audit_events={audits}")
        large = measure()
        for route, count in large.items():
            self.assertLessEqual(count, small[route]+1, route)
            self.assertLessEqual(count, 25 if route in ("ai_operations", "storage_operations", "billing_operations") else 15, route)
        self.assertEqual(self.client.get(reverse("internal_ops:customers")).context["customer_count"], customers)
        response = self.client.get(reverse("internal_ops:audit"))
        self.assertEqual(response.context["event_count"], audits)
        self.assertTrue(response.context["navigation"]["next_url"])

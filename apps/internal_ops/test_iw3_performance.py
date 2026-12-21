"""IW3 fixed-query and bounded-read contracts, without wall-clock assertions."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import AIUsageAccount, AIUsagePeriod, Subscription
from apps.notifications.models import EmailAttempt, EmailDelivery
from config.db_connection_policy import pool_client_age
from .iw3_fixtures import seed_audits, seed_workspaces
from .models import InternalAuditEvent
from .pagination import window
from .resource_views import _photographer_rows

User = get_user_model()


class PoolClientPolicyTests(SimpleTestCase):
    def test_default_disabled_and_opt_in_bounded(self):
        self.assertEqual(pool_client_age({}), 0)
        for age in ("0", "30", "60"):
            self.assertEqual(pool_client_age({"DB_POOL_CLIENT_CONN_MAX_AGE": age}), int(age))
        for age in ("-1", "61", "None", "invalid", "999"):
            with self.assertRaises(ImproperlyConfigured):
                pool_client_age({"DB_POOL_CLIENT_CONN_MAX_AGE": age})


class InternalQueryBudgetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw3-admin@example.invalid", password="test-pass-123")
        seed_workspaces(0, 100)

    def setUp(self):
        self.client.force_login(self.admin)

    def test_workspace_projection_has_constant_query_count_and_correct_values(self):
        before = (Subscription.objects.count(), AIUsageAccount.objects.count(), AIUsagePeriod.objects.count())
        for size in (10, 100):
            with self.assertNumQueries(3):
                ai = _photographer_rows(limit=size, purpose="ai")
            with self.assertNumQueries(4):
                storage = _photographer_rows(limit=size, purpose="storage")
            self.assertEqual(len(ai), size)
            self.assertEqual(len(storage), size)
            self.assertEqual(ai[0]["ai"]["included_remaining"], 475)
            self.assertEqual(ai[0]["ai"]["purchased_available"], 90)
            self.assertNotIn("storage_bytes", ai[0])
            self.assertEqual(storage[0]["storage_bytes"], 2048)
            self.assertNotIn("ai", storage[0])
        self.assertEqual(before, (Subscription.objects.count(), AIUsageAccount.objects.count(), AIUsagePeriod.objects.count()))

    @patch("apps.core.context_processors.pricing_catalog")
    @patch("apps.dashboard.access.available_studio_accesses")
    def test_internal_shell_skips_unused_catalog_and_studio_navigation(self, studio, pricing):
        for route in ("customers", "employees", "ai_operations", "storage_operations", "billing_operations", "audit"):
            with self.subTest(route=route):
                response = self.client.get(reverse(f"internal_ops:{route}"))
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.headers["Cache-Control"])
        studio.assert_not_called()
        pricing.assert_not_called()

    def test_customer_list_is_bounded_and_uses_same_number_of_queries_for_10_and_50(self):
        from .customer_command import refresh_customer_command
        refresh_customer_command()  # Directory totals now come from a measured snapshot.
        counts = []
        for query in ("iw3-studio-9", "iw3-studio"):
            with CaptureQueriesContext(connection) as captured:
                response = self.client.get(reverse("internal_ops:customers"), {"q": query})
            self.assertEqual(response.status_code, 200)
            self.assertLessEqual(len(response.context["customer_rows"]), 50)
            self.assertEqual(response.context["customer_count"], 100)
            counts.append(len(captured))
        self.assertLessEqual(counts[1], counts[0]+1)
        self.assertLessEqual(counts[1], 15)

    def test_keyset_handles_ties_and_revalidates_scope(self):
        seed_audits(105)
        stamp = timezone.now()
        InternalAuditEvent.objects.update(created_at=stamp)
        request = RequestFactory().get("/internal/audit/")
        queryset = InternalAuditEvent.objects.all()
        with self.assertNumQueries(1):
            first, nav = window(request, queryset, ("-created_at", "-pk"))
        request2 = RequestFactory().get("/internal/audit/" + nav["next_url"])
        with self.assertNumQueries(1):
            second, nav2 = window(request2, queryset, ("-created_at", "-pk"))
        third, _ = window(RequestFactory().get("/internal/audit/" + nav2["next_url"]),
            queryset, ("-created_at", "-pk"))
        self.assertEqual([len(first), len(second), len(third)], [50, 50, 5])
        self.assertEqual(len({r.pk for r in first+second+third}), 105)
        hidden, _ = window(request2, queryset.none(), ("-created_at", "-pk"))
        self.assertEqual(hidden, [])
        altered = RequestFactory().get("/internal/audit/", {"cursor": request2.GET["cursor"] + "x"})
        rows, _ = window(altered, queryset, ("-created_at", "-pk"))
        self.assertEqual([r.pk for r in rows], [r.pk for r in first])
        changed = RequestFactory().get("/internal/audit/", {"cursor": request2.GET["cursor"], "q": "changed"})
        rows, _ = window(changed, queryset, ("-created_at", "-pk"))
        self.assertEqual([r.pk for r in rows], [r.pk for r in first])

    def test_resource_pages_have_independent_cursors_and_no_private_fields(self):
        first = self.client.get(reverse("internal_ops:ai_operations"))
        self.assertEqual(len(first.context["workspace_rows"]), 50)
        second = self.client.get(reverse("internal_ops:ai_operations") + first.context["workspace_nav"]["next_url"])
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(second.context["workspace_rows"]), 50)
        self.assertFalse({r["workspace_id"] for r in first.context["workspace_rows"]}
                         & {r["workspace_id"] for r in second.context["workspace_rows"]})
        self.assertNotContains(second, "Synthetic studio")
        self.assertNotContains(second, "iw3-studio-99@example.invalid")

    def test_email_previews_and_detail_history_are_bounded(self):
        row = EmailDelivery.objects.create(idempotency_key="iw3-preview", event_key="iw3-preview",
            subject="Synthetic", plain_body="PRIVATE-IW3-BODY", recipients=["synthetic@example.invalid"],
            status=EmailDelivery.Status.SENT, attempt_count=55)
        EmailAttempt.objects.bulk_create([EmailAttempt(delivery=row, number=i,
            started_at=timezone.now(), outcome="sent") for i in range(1, 56)])
        response = self.client.get(reverse("internal_ops:email_operations"))
        delivery = next(item for item in response.context["deliveries"] if item.pk == row.pk)
        self.assertEqual([attempt.number for attempt in delivery.preview_attempts], [55, 54, 53])
        self.assertNotContains(response, "PRIVATE-IW3-BODY")
        detail = reverse("internal_ops:email_delivery_detail", args=[row.pk])
        response = self.client.get(detail)
        self.assertEqual(len(response.context["attempts"]), 50)
        second = self.client.get(detail + response.context["navigation"]["next_url"])
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(second.context["attempts"]), 5)
        self.assertEqual(second.context["current"].number, 55)

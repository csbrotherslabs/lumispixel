"""Focused IP2 contracts; no production infrastructure or database required."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory, SimpleTestCase

from apps.core.context_processors import NON_CATALOG_DOCUMENTS, marketing_pricing, studio_navigation
from apps.dashboard.access import StudioAccess
from apps.dashboard.models import StudioMembership
from apps.internal_ops.context_processors import internal_workspace
from apps.notifications.templatetags.notification_tags import unread_notifications
from config.ip1_targets import pool_connection_age


class SharedPresentationTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_audited_documents_do_not_load_marketing_catalog(self):
        for route in NON_CATALOG_DOCUMENTS:
            with self.subTest(route=route):
                request = self.factory.get("/")
                request.resolver_match = SimpleNamespace(view_name=route)
                with patch("apps.core.context_processors.pricing_catalog") as catalog:
                    self.assertEqual(marketing_pricing(request), {
                        "marketing_pricing_plans": [], "marketing_pricing_comparison": [],
                    })
                    catalog.assert_not_called()

    def test_public_and_unreviewed_catalog_contract_preserved(self):
        for route, comparison in (
            ("core:index", True), ("core:pricing", True),
            ("photographer_workspace:billing", False),
        ):
            with self.subTest(route=route):
                request = self.factory.get("/")
                request.resolver_match = SimpleNamespace(view_name=route)
                with patch("apps.core.context_processors.pricing_catalog", return_value=[]) as catalog:
                    marketing_pricing(request)
                    catalog.assert_called_once_with(include_comparison=comparison, request=request)

    def test_standalone_shell_does_not_resolve_navigation(self):
        request = self.factory.get("/")
        request._standalone_presentation = True
        with patch("apps.dashboard.access.available_studio_accesses") as accesses:
            self.assertEqual(studio_navigation(request)["workspace_choices"], [])
            self.assertFalse(internal_workspace(request)["can_access_internal_workspace"])
            accesses.assert_not_called()

    @patch("apps.notifications.templatetags.notification_tags.visible_notifications")
    def test_notification_reuse_is_request_and_user_local(self, visible):
        request = self.factory.get("/")
        user = Mock(pk=10, is_authenticated=True)
        request.user = user
        query = visible.return_value.filter.return_value
        query.count.return_value = 7
        self.assertEqual(unread_notifications({"request": request}), 7)
        self.assertEqual(unread_notifications({"request": request}), 7)
        query.count.assert_called_once()
        user.pk = 11
        query.count.return_value = 2
        self.assertEqual(unread_notifications({"request": request}), 2)
        self.assertEqual(query.count.call_count, 2)
        other = self.factory.get("/")
        other.user = user
        self.assertEqual(unread_notifications({"request": other}), 2)
        self.assertEqual(query.count.call_count, 3)

    @patch("apps.notifications.templatetags.notification_tags.visible_notifications")
    def test_post_notification_counts_are_not_cached(self, visible):
        request = self.factory.post("/")
        request.user = Mock(pk=10, is_authenticated=True)
        count = visible.return_value.filter.return_value.count
        count.side_effect = [5, 4]
        self.assertEqual(unread_notifications({"request": request}), 5)
        self.assertEqual(unread_notifications({"request": request}), 4)

    def test_access_grants_reused_within_one_access_object(self):
        role = Mock(studio_id=1, archived=False, code="manager", explicit_authorization=False)
        role.grants.values_list.return_value = [("clients", "all"), ("clients.view", "all")]
        membership = SimpleNamespace(
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.MANAGER,
            studio_id=1, access_role_id=2, access_role=role,
        )
        access = StudioAccess(SimpleNamespace(pk=1), membership.role, membership)
        self.assertTrue(access.allows("clients"))
        self.assertTrue(access.allows_action("clients.view"))
        self.assertFalse(access.allows("billing"))
        role.grants.values_list.assert_called_once_with("permission", "scope")
        # A newly resolved access must fetch again (no global cache).
        second = StudioAccess(access.studio, membership.role, membership)
        role.grants.values_list.return_value = []
        self.assertFalse(second.allows("clients"))
        self.assertEqual(role.grants.values_list.call_count, 2)


class PoolExperimentTests(SimpleTestCase):
    def setUp(self):
        self.config = {
            "DEBUG": True, "DB_TRANSACTION_POOLING": True,
            "DATABASES": {"default": {
                "ENGINE": "django.db.backends.postgresql", "CONN_MAX_AGE": 0,
                "CONN_HEALTH_CHECKS": True, "DISABLE_SERVER_SIDE_CURSORS": True,
                "OPTIONS": {"prepare_threshold": None},
            }},
        }

    def test_opt_in_and_bounds(self):
        self.assertIsNone(pool_connection_age(self.config, {}))
        for value in ("0", "30", "60"):
            self.assertEqual(pool_connection_age(self.config, {"LUMISPIXEL_IP1_POOL_CONN_MAX_AGE": value}), int(value))
        self.assertEqual(self.config["DATABASES"]["default"]["CONN_MAX_AGE"], 0)
        for value in ("-1", "61", "None", "abc"):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                pool_connection_age(self.config, {"LUMISPIXEL_IP1_POOL_CONN_MAX_AGE": value})

    def test_unsafe_pool_policy_rejected(self):
        env = {"LUMISPIXEL_IP1_POOL_CONN_MAX_AGE": "60"}
        for key in ("CONN_HEALTH_CHECKS", "DISABLE_SERVER_SIDE_CURSORS"):
            with self.subTest(key=key):
                db = self.config["DATABASES"]["default"]
                db[key] = False
                with self.assertRaises(ImproperlyConfigured):
                    pool_connection_age(self.config, env)
                db[key] = True
        self.config["DB_TRANSACTION_POOLING"] = False
        with self.assertRaises(ImproperlyConfigured):
            pool_connection_age(self.config, env)

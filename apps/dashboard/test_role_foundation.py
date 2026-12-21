from types import SimpleNamespace
from unittest.mock import Mock
from django.test import SimpleTestCase
from apps.dashboard.access import StudioAccess, ROLE_PERMISSIONS
from apps.dashboard.models import StudioMembership
from apps.dashboard.permission_catalog import LEGACY, TEMPLATES, PERMISSIONS


class RoleFoundationTests(SimpleTestCase):
    def test_legacy_catalog_matches_existing_presets(self):
        self.assertEqual(LEGACY, ROLE_PERMISSIONS)
        for _, permissions, _ in TEMPLATES.values():
            self.assertTrue(set(permissions) <= PERMISSIONS)

    def test_unknown_permission_denied_even_for_owner(self):
        access = StudioAccess(SimpleNamespace(pk=1), "owner")
        self.assertFalse(access.allows("unknown"))
        self.assertTrue(access.allows("settings"))

    def test_cross_studio_role_denied(self):
        member = SimpleNamespace(status="active", studio_id=1, role="photographer",
            access_role_id=1, access_role=SimpleNamespace(studio_id=2, archived=False, code="photographer"))
        self.assertFalse(StudioAccess(SimpleNamespace(pk=1), "photographer", member).allows("galleries"))

    def test_grants_cannot_expand_legacy_privileges(self):
        grants = Mock()
        grants.values_list.return_value = [("galleries", "assigned"), ("financials", "all"),
            ("bookings", "all"), ("assign_owner", "all")]
        member = SimpleNamespace(status="active", studio_id=1, role="photographer",
            access_role_id=1, access_role=SimpleNamespace(studio_id=1, archived=False, code="custom", grants=grants))
        access = StudioAccess(SimpleNamespace(pk=1), "photographer", member)
        self.assertTrue(access.allows("galleries"))
        self.assertFalse(access.allows("financials"))
        self.assertFalse(access.allows("bookings"))
        self.assertFalse(access.allows("assign_owner"))

from types import SimpleNamespace
from unittest.mock import Mock

from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase

from .access import StudioAccess
from .models import StudioMembership
from .route_permissions import route_actions, require_dispatch_action, require_route


class GranularAuthorizationTests(SimpleTestCase):
    def access(self, grants):
        role = SimpleNamespace(studio_id=1, archived=False, code="custom", grants=Mock())
        role.grants.values_list.side_effect = lambda *args, **kwargs: (
            list(grants) if kwargs.get("flat") else list(grants.items()))
        member = SimpleNamespace(status=StudioMembership.Status.ACTIVE,
            studio_id=1, role=StudioMembership.Role.PHOTOGRAPHER,
            access_role_id=1, access_role=role)
        return StudioAccess(SimpleNamespace(pk=1), member.role, member)

    def test_explicit_denial_and_inheritance(self):
        access = self.access({"galleries": "assigned", "galleries.view": "assigned",
                              "galleries.delete": "none", "clients": "assigned"})
        self.assertTrue(access.allows_action("galleries.view"))
        self.assertFalse(access.allows_action("galleries.delete"))
        self.assertFalse(access.allows_action("galleries.create"))
        self.assertTrue(access.allows_action("clients.update"))
        self.assertNotIn("galleries.delete", access.effective_permissions)

    def test_legacy_ceiling(self):
        access = self.access({"financials": "all", "galleries": "all",
                              "assign_owner": "assigned"})
        self.assertFalse(access.allows("financials"))
        self.assertFalse(access.allows("galleries"))
        self.assertFalse(access.allows("assign_owner"))

    def test_dispatch_requires_exact_action(self):
        access = self.access({"galleries": "assigned", "galleries.view": "assigned",
                              "galleries.update": "assigned"})
        mapping = {"archive": "update", "delete": "delete"}
        require_dispatch_action(access, "galleries", "archive", mapping)
        for action in ("delete", "unknown"):
            with self.assertRaises(PermissionDenied):
                require_dispatch_action(access, "galleries", action, mapping)

    def test_route_classification(self):
        self.assertEqual(route_actions("gallery_actions", "POST"), ("galleries.view",))
        self.assertEqual(route_actions("invoice_action", "POST"), ("financials.view",))
        self.assertEqual(route_actions("create_gallery", "GET"), ("galleries.create",))
        self.assertEqual(route_actions("gallery_photo_bulk_download", "POST"), ("galleries.view",))

    def test_contract_routes_are_owner_only(self):
        access = self.access({"bookings": "assigned", "bookings.view": "assigned",
                              "bookings.update": "assigned", "financials": "all"})
        for name in ("contract_preview", "contract_send", "signed_contract_pdf_download", "client_contracts"):
            with self.subTest(name=name), self.assertRaises(PermissionDenied):
                require_route(access, name, "GET")

    def test_mutation_requires_module_view(self):
        access = self.access({"galleries": "assigned", "galleries.view": "none", "galleries.update": "assigned"})
        with self.assertRaises(PermissionDenied):
            require_route(access, "edit_gallery", "POST")

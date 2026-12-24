from unittest.mock import Mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from .print_catalog import print_catalog


class GalleryWorkspaceRefreshTests(SimpleTestCase):
    def test_catalog_preserves_caller_scope_and_excludes_digital_products(self):
        scoped = Mock()
        result = print_catalog(scoped)
        scoped.filter.assert_called_once_with(
            active=True, product_type__in=("print", "canvas", "framed_print", "photo_album")
        )
        scoped.filter.return_value.prefetch_related.assert_called_once_with("variants")
        self.assertIs(result, scoped.filter.return_value.prefetch_related.return_value)

    def test_published_studio_link(self):
        html = render_to_string("galleries/components/studio_home.html", {
            "name": "A & B", "url": "/studio/example/",
        })
        self.assertIn('href="/studio/example/"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertIn("A &amp; B", html)

    def test_unpublished_studio_remains_text(self):
        html = render_to_string("galleries/components/studio_home.html", {
            "name": "A <B>", "url": "",
        })
        self.assertEqual(html.strip(), "A &lt;B&gt;")

    def test_access_is_one_page_with_independent_invitation_actions(self):
        html = render_to_string("photographer_workspace/galleries/client_access.html", {
            "gallery": {"pk": 3, "name": "Example", "visibility": "private"},
            "invitations": [{"pk": 7, "client_name": "A & B", "email": "client@example.test",
                             "status": "active", "registered_owner": True}],
            "stable_gallery_url": "https://example.test/gallery/",
            "review_summary": {"owners": 1},
            "csrf_token": "test-token",
        })
        for section in ("ca-permissions", "client-share"):
            self.assertIn(f'<details open class="ca-box" id="{section}">', html)
        self.assertIn('aria-label="Client invitation list"', html)
        self.assertNotIn('role="tablist"', html)
        self.assertNotIn('class="gw-jump"', html)
        self.assertLess(html.index('id="invite-client"'), html.index('id="ca-permissions"'))
        self.assertLess(html.index('id="ca-permissions"'), html.index('id="client-share"'))
        self.assertEqual(html.count('name="visibility" form="client-access-settings"'), 3)
        self.assertEqual(html.count('value="save_access"'), 1)
        self.assertIn('data-invite-confirm', html)
        self.assertIn('id="invite-actions-7"', html)
        self.assertIn('A &amp; B', html)
        self.assertIn('?tab=ai-tools#ai-photo-discovery', html)
        self.assertNotIn('data-ai-discovery-url=', html)
        self.assertNotIn('name="purchase_prints"', html)

    def test_invite_and_governed_actions(self):
        with self.settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True):
            html = render_to_string("photographer_workspace/galleries/client_access.html", {
                "gallery": {"pk": 3}, "can_send_invitations": True,
                "stable_gallery_url": "https://example.test/gallery/", "csrf_token": "test-token",
                "invitations": [
                    {"pk": 7, "client_name": "A", "email": "a@example.test", "status": "active", "signal": "attention"},
                    {"pk": 8, "client_name": "B", "email": "b@example.test", "status": "active", "registered_owner": True},
                ],
            })
        self.assertIn('type="email" name="email"', html)
        self.assertIn("Invite by email", html)
        self.assertIn("lp-review-light is-attention", html)
        self.assertIn('class="ca-idle"', html)
        self.assertEqual(html.count("Nominate as owner"), 1)
        self.assertIn("Review ownership", html)

    def test_store_print_permission_requires_edit_access(self):
        context = {"gallery": {"pk": 3}, "store": {"currency": "USD"}, "csrf_token": "test-token"}
        template = "photographer_workspace/galleries/store.html"
        self.assertNotIn('name="purchase_prints"', render_to_string(template, context))
        for enabled, next_value in [(True, "0"), (False, "1")]:
            html = render_to_string(template, dict(context, can_edit_print_access=True, print_permission=enabled))
            self.assertIn('value="save_print_access"', html)
            self.assertIn(f'name="purchase_prints" value="{next_value}"', html)

    def test_nomination_available_without_deletion_controls(self):
        with self.settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True,
                           GALLERY_DELETION_REQUESTS_ENABLED=False,
                           GALLERY_ASSET_REMOVAL_ENABLED=False,
                           GALLERY_DELETION_EXECUTION_ENABLED=False):
            html = render_to_string("photographer_workspace/galleries/client_access.html", {
                "gallery": {"pk": 3, "name": "Example"}, "csrf_token": "test-token",
                "stable_gallery_url": "https://example.test/gallery/",
                "invitations": [
                    {"pk": i, "client_name": "Test", "email": f"{i}@example.test", "status": status}
                    for i, status in enumerate(("pending", "active", "disabled", "not_sent"), 1)
                ],
            })
        self.assertEqual(html.count("Nominate as owner"), 2)
        self.assertNotIn("ownership management is turned off", html)
        self.assertNotIn('id="gallery-deletion"', html)

    def test_review_allows_retention_and_decline_without_execution(self):
        from uuid import uuid4

        for kind in ("", "photos", "albums"):
            for approved in (False, True):
                html = render_to_string("galleries/_deletion_panel.html", {
                    "gallery": {"public_id": uuid4(), "retention_type": "indefinite"},
                    "csrf_token": "test-token", "inline_review": True,
                    "deletion": {"pk": 1, "studio": True, "asset_kind": kind, "selection": [],
                                 "review": approved, "can_date": approved, "execution": False,
                                 "revision": 1, "retained": False, "total": 2, "count": 2 if approved else 1},
                })
                self.assertEqual('value="set_retention"' in html, approved)
                self.assertEqual('value="decline"' in html, approved)
                self.assertNotIn('value="execute"', html)

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.exceptions import PermissionDenied
from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings

from .gallery_overview import expiry_notice, overview


@override_settings(TIME_ZONE="UTC", GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=True,
                   VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True)
class GalleryOverviewTests(SimpleTestCase):
    def setUp(self):
        studio = SimpleNamespace(pk=2, user_id=3)
        access = SimpleNamespace(studio=studio, membership=None, allows_action=lambda key: False)
        self.request = SimpleNamespace(studio=studio, studio_access=access,
            user=SimpleNamespace(pk=3, is_authenticated=True, can_login=True))
        self.gallery = SimpleNamespace(pk=4, photographer_id=2, ownership_revision=5,
                                       expires_at=None, ownership_relinquishments=Mock())
        self.photo = self.manager("apps.galleries.models.GalleryPhoto.objects")
        self.settings = self.manager("apps.galleries.models.GallerySettings.objects")
        self.pending = self.manager("apps.visual_search.access_requests.PrivateGalleryAccessRequest.objects")
        self.aggregate = self.photo.for_photographer.return_value.filter.return_value.aggregate
        self.aggregate.return_value = dict(total=4, complete=3, failed=1)
        self.pending.filter.return_value.count.return_value = 2
        self.gallery.ownership_relinquishments.filter.return_value.exists.return_value = True

    def manager(self, name):
        manager = patch(name)
        self.addCleanup(manager.stop)
        return manager.start()

    def test_scoped_counts_and_current_transfer(self):
        data = overview(self.request, self.gallery, [{"name": "One", "selected": True},
                                                    {"name": "Two", "selected": False}])
        self.assertEqual((data["progress"], data["failed"], data["requests"]), (75, 1, 2))
        self.assertEqual(data["team"], ["One"])
        self.assertTrue(data["transfer"])
        self.gallery.ownership_relinquishments.filter.assert_called_once_with(
            status="pending", ownership_revision=5, transfer__status="pending")
        self.pending.filter.assert_called_once_with(invitation__gallery=self.gallery,
            invitation__gallery__photographer=self.request.studio, status="pending")
        self.photo.for_photographer.assert_called_once_with(self.request.studio)
        self.photo.for_photographer.return_value.filter.assert_called_once_with(gallery=self.gallery)

    def test_no_early_completion(self):
        for total, complete, expected in [(0, 0, None), (1, 0, 0), (500, 499, 99), (3, 3, 100)]:
            self.aggregate.return_value = dict(total=total, complete=complete, failed=0)
            self.assertEqual(overview(self.request, self.gallery, [])["progress"], expected)

    def test_member_cannot_see_private_counts(self):
        self.request.studio_access.membership = object()
        result = overview(self.request, self.gallery, [])
        self.assertFalse(result["can_edit"] or result["requests"] or result["transfer"])
        self.pending.filter.assert_not_called()
        self.gallery.ownership_relinquishments.filter.assert_not_called()

    @override_settings(GALLERY_OWNERSHIP_MANAGEMENT_ENABLED=False,
                       VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=False)
    def test_features_off(self):
        overview(self.request, self.gallery, [])
        self.pending.filter.assert_not_called()
        self.gallery.ownership_relinquishments.filter.assert_not_called()

    def test_foreign_gallery_rejected(self):
        self.gallery.photographer_id = 8
        with self.assertRaises(PermissionDenied):
            overview(self.request, self.gallery, [])
        self.photo.for_photographer.assert_not_called()

    def test_expiration_boundaries(self):
        now = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
        self.assertFalse(expiry_notice(None, now))
        self.assertFalse(expiry_notice(now + timedelta(days=8), now))
        for hours, fragment in [(168, "7 days"), (24, "tomorrow"), (2, "today"), (0, "expired")]:
            self.assertIn(fragment, expiry_notice(now + timedelta(hours=hours), now))

    def test_quick_actions_without_editor(self):
        markup = render_to_string("photographer_workspace/galleries/components/overview.html",
            {"gallery": self.gallery, "overview": {"downloads": None}})
        for label in ("Quick Actions", "Upload photos", "Manage photos", "Manage sharing", "Not configured"):
            self.assertIn(label, markup)
        for private in ("assigned_members", "Manage team", "lp-go-alerts"):
            self.assertNotIn(private, markup)

    def test_shared_hero_skips_overview_only_queries(self):
        from .gallery_overview import hero_context

        hero = hero_context(self.request, self.gallery)
        self.assertEqual(hero["progress"], 75)
        self.assertTrue(hero["can_edit"])
        self.settings.filter.assert_not_called()
        self.pending.filter.assert_not_called()
        self.gallery.ownership_relinquishments.filter.assert_not_called()

    def test_original_quick_actions(self):
        markup = render_to_string("photographer_workspace/galleries/components/overview.html",
                                  {"gallery": self.gallery})
        self.assertIn("lp-gw-quick-actions", markup)
        self.assertIn('class="is-emphasis"', markup)
        for label in ("Upload photos", "Manage photos", "Manage sharing"):
            self.assertIn(label, markup)


class GalleryAlbumLibraryTests(SimpleTestCase):
    def test_visibility_scope_and_escaped_search(self):
        markup = render_to_string("photographer_workspace/galleries/components/album_listing.html", {
            "gallery": {"pk": 4}, "album_q": "A&B", "album_visibility": "client_only",
            "album_sort": "name", "album_total": 2, "album_page": {"paginator": {"count": 0}},
            "album_summary": [{"kind": "client", "filter": "client_only", "value": 2}],
        })
        self.assertIn("q=A%26B&amp;sort=name&amp;visibility=client_only", markup)
        self.assertIn('aria-current="true"', markup)
        self.assertIn('name="visibility" value="client_only"', markup)
        self.assertIn("No albums found", markup)

    def test_single_album_fallback_and_delete_confirmation(self):
        markup = render_to_string("photographer_workspace/galleries/components/album_listing.html", {
            "gallery": {"pk": 4}, "album_total": 1, "album_page": {"paginator": {"count": 1}},
            "albums": [{"pk": 5, "name": "Family", "visibility": "hidden", "photo_count": 0}],
        })
        for marker in ("is-single", "No cover available", "data-album-delete", "data-album-cancel",
                       'type="button" data-album-delete', 'method="post"', 'data-layout="grid"'):
            self.assertIn(marker, markup)


class GalleryAccessSectionTests(SimpleTestCase):
    def render_access(self, attention=False):
        return render_to_string("photographer_workspace/galleries/client_access.html", {
            "gallery": SimpleNamespace(pk=1, name="Test", visibility="private"),
            "stable_gallery_url": "https://example.com/gallery/",
            "review_summary": {"attention": attention, "count": 1},
            "invitations": [], "permission_groups": [], "watermark_options": [],
        })

    def test_expanded_sections_and_external_settings_controls(self):
        markup = self.render_access()
        self.assertEqual(markup.count("<details open "), 6)
        self.assertIn('id="client-engagement"', markup)
        self.assertIn('id="ca-protection"', markup)
        self.assertIn('form="client-access-settings" value="private" checked', markup)
        self.assertIn('type="reset" form="client-access-settings"', markup)
        self.assertIn('type="submit" form="client-access-settings"', markup)
        self.assertIn('id="ca-invite"', markup)

    def test_pending_without_attention_has_no_review_banner(self):
        self.assertNotIn("data-review-requests", self.render_access())
        self.assertIn("data-review-requests", self.render_access(attention=True))

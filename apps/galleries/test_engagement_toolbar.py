from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.social_previews.models import SharingPreference
from .analytics import track_gallery_event
from .engagement import OPTIONS, visibility
from .models import Gallery, GalleryAnalyticsEvent, GalleryPermission, GalleryPhoto, GalleryPhotoComment
from .views import _paginate_client_gallery_photos


@override_settings(SOCIAL_PHOTO_EXPORTS_ENABLED=True)
class EngagementToolbarTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user(email="engagement-owner@example.com")
        self.first = User.objects.create_user(email="first@example.com")
        self.second = User.objects.create_user(email="second@example.com")
        studio = PhotographerProfile.objects.create(user=owner, slug="engagement-studio")
        self.gallery = Gallery.objects.create(photographer=studio, name="Event", slug="event",
                                              status="published", visibility="public", published_at=timezone.now())
        self.rules = GalleryPermission.objects.create(gallery=self.gallery, view_gallery=True, comment=True,
                                                      download_images=True, favorite_photos=True, watermark="none")
        self.photos = [GalleryPhoto.objects.create(gallery=self.gallery, photographer=studio,
                                                  original_name=f"{i}.jpg", status="completed", is_visible=i < 3)
                       for i in range(4)]

    def page(self, user, **params):
        request = RequestFactory().get("/", params)
        request.user = user
        return _paginate_client_gallery_photos(request, self.gallery, policy=self.rules)

    def event(self, user, photo, kind="photo_view", source="photo_preview"):
        track_gallery_event(gallery=self.gallery, user=user, photo=photo, event_type=kind, source=source)

    @patch("apps.galleries.views.CLIENT_GALLERY_PAGE_SIZE", 1)
    def test_personal_filters_before_paging(self):
        for photo in (self.photos[0], self.photos[1], self.photos[0], self.photos[3]):
            self.event(self.first, photo)
        self.event(self.second, self.photos[2])
        page, photos = self.page(self.first, activity="views")
        self.assertEqual(photos, [self.photos[0]])
        self.assertEqual(page.paginator.count, 2)
        self.assertEqual(page.engagement["activities"][0][-1], 2)
        self.assertEqual(page.engagement["totals"][0][-1], 4)
        self.assertEqual(self.page(self.first, activity="views", page=2)[1], [self.photos[1]])
        self.assertEqual(self.page(self.second, activity="views")[1], [self.photos[2]])

    def test_comments_and_handoffs_are_scoped(self):
        for user, photo in [(self.first, self.photos[0]), (self.second, self.photos[1])]:
            GalleryPhotoComment.objects.create(gallery=self.gallery, author=user, photo=photo, body="Nice")
        self.event(self.first, self.photos[0], GalleryAnalyticsEvent.EventType.SHARE, "photo_handoff")
        self.event(self.first, self.photos[1], GalleryAnalyticsEvent.EventType.SHARE, "client_gallery")
        self.assertEqual(self.page(self.first, activity="comments")[1], [self.photos[0]])
        self.assertEqual(self.page(self.first, activity="shares")[1], [self.photos[0]])
        self.assertFalse(self.page(AnonymousUser(), activity="comments")[0].engagement["activities"])

    def test_visibility_defaults_and_disable(self):
        self.assertEqual(visibility(None), dict.fromkeys(OPTIONS, True))
        SharingPreference.objects.create(gallery=self.gallery, engagement_visibility=dict.fromkeys(OPTIONS, False))
        self.event(self.first, self.photos[0])
        page, photos = self.page(self.first, activity="views")
        self.assertEqual(len(photos), 3)
        self.assertFalse(page.engagement["totals"])
        self.assertFalse(page.engagement["activities"])
        self.assertFalse(page.engagement["active"])

    def test_large_gallery_paging_has_bounded_query_count(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from .views import CLIENT_GALLERY_PAGE_SIZE

        self.event(self.first, self.photos[0])
        self.page(self.first)  # Resolve cached gallery preferences.
        with CaptureQueriesContext(connection) as baseline:
            self.page(self.first)
        GalleryPhoto.objects.bulk_create([
            GalleryPhoto(gallery=self.gallery, photographer=self.gallery.photographer,
                         original_name=f"frame-{i}.jpg", status="completed", is_visible=True)
            for i in range(2000)
        ], batch_size=250)
        with CaptureQueriesContext(connection) as large:
            page, photos = self.page(self.first, page=2)
        self.assertEqual(page.paginator.count, 2003)
        self.assertEqual(len(photos), CLIENT_GALLERY_PAGE_SIZE)
        self.assertLessEqual(len(large), len(baseline))
        self.assertEqual(self.page(self.first, activity="views")[1], [self.photos[0]])

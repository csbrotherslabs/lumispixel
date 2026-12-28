"""Resolve shared photo links only within an already authorized gallery."""
from unittest.mock import patch

from django.http import Http404
from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from .models import Gallery, GalleryPermission, GalleryPhoto
from .views import _paginate_client_gallery_photos


class SharedPhotoLinks(TestCase):
    def setUp(self):
        owner = User.objects.create_user(email="links@example.com", password="testpass")
        self.studio = PhotographerProfile.objects.create(user=owner, slug="link-studio")
        self.gallery = Gallery.objects.create(photographer=self.studio, status="published", visibility="public",
                                              slug="links", name="Links", published_at=timezone.now())
        self.rules = GalleryPermission.objects.create(gallery=self.gallery, share_gallery=True)
        self.first = self.photo(self.gallery)
        self.last = self.photo(self.gallery)

    def photo(self, gallery):
        return GalleryPhoto.objects.create(gallery=gallery, photographer=self.studio,
                                           original_name="link.jpg", status="completed", is_visible=True)

    def page(self, value):
        request = RequestFactory().get("/", {"photo": str(value)})
        return _paginate_client_gallery_photos(request, self.gallery)

    @patch("apps.galleries.views.CLIENT_GALLERY_PAGE_SIZE", 1)
    def test_resolves_page_and_tied_timestamps(self):
        GalleryPhoto.objects.filter(pk=self.last.pk).update(created_at=self.first.created_at)
        page, photos = self.page(self.last.pk)
        self.assertEqual(page.number, 2)
        self.assertEqual(page.linked_photo, str(self.last.pk))
        self.assertEqual([p.pk for p in photos], [self.last.pk])

    def test_hidden_or_disabled(self):
        self.last.is_visible = False
        self.last.save(update_fields=["is_visible"])
        with self.assertRaises(Http404):
            self.page(self.last.pk)
        self.rules.share_gallery = False
        self.rules.save(update_fields=["share_gallery"])
        self.gallery.refresh_from_db()
        with self.assertRaises(Http404):
            self.page(self.first.pk)

    def test_cross_gallery_and_invalid_ids(self):
        other = Gallery.objects.create(photographer=self.studio, slug="other-link", name="Other",
                                       status="published", visibility="public", published_at=timezone.now())
        for value in (self.photo(other).pk, "0", "-1", "9223372036854775808", "x", "١"):
            with self.subTest(value=value), self.assertRaises(Http404):
                self.page(value)

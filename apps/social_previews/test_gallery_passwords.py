from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.hashers import check_password
from django.http import Http404
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.galleries.models import AccessToken, Gallery, GalleryInvitation, GalleryPermission
from apps.galleries.views import _client_gallery_access
from .links import gallery_code
from .models import GalleryPassword
from .preferences import save_access


@override_settings(SOCIAL_PREVIEWS_ENABLED=False)
class GalleryPasswordTests(TestCase):
    secret = "Sunset Sample! 04728"

    def setUp(self):
        self.owner = User.objects.create_user(email="studio@example.com", password="testpass")
        self.studio = PhotographerProfile.objects.create(user=self.owner, slug="locked-studio")
        self.gallery = Gallery.objects.create(
            photographer=self.studio, name="Confidential shoot", slug="locked-shoot",
            status="published", visibility="private", published_at=timezone.now(),
        )
        self.policy = GalleryPermission.objects.create(gallery=self.gallery, view_gallery=True)
        self.url = reverse("galleries:stable_gallery_access", args=[self.gallery.public_id])
        self.unlock = reverse("galleries:unlock_gallery", args=[self.gallery.public_id])
        self.assertEqual(self.save(self.secret).status_code, 302)

    def save(self, password, visibility="password"):
        request = RequestFactory().post("/", {"visibility": visibility, "gallery_password": password})
        request.studio = self.studio
        request.user = self.owner
        request.studio_access = SimpleNamespace(membership=None)
        with patch("apps.social_previews.preferences.messages.success"):
            return save_access(request, self.gallery, Gallery.objects.all())

    def test_short_and_long_links_and_rotation(self):
        for url in (self.url, "/g/" + gallery_code(self.gallery.public_id)):
            response = self.client.get(url)
            self.assertContains(response, "Protected gallery")
            self.assertNotContains(response, self.gallery.name)
            self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(Client(enforce_csrf_checks=True).post(
            self.unlock, {"gallery_password": self.secret}).status_code, 403)
        self.assertEqual(self.client.post(self.unlock, {"gallery_password": self.secret,
                                                        "photo": "17"}).url, self.url + "?photo=17")
        self.assertNotContains(self.client.get(self.url), "Protected gallery")
        self.assertContains(Client().get(self.url), "Protected gallery")
        self.assertEqual(self.save("Replacement! 93725").status_code, 302)
        self.assertContains(self.client.get(self.url), "Protected gallery")
        self.assertEqual(self.client.post(self.unlock, {"gallery_password": self.secret}).status_code, 403)

    def test_keep_change_and_retire(self):
        encoded = GalleryPassword.objects.get(gallery=self.gallery).encoded
        self.assertTrue(check_password(self.secret, encoded))
        self.assertNotIn(self.secret, encoded)
        self.assertEqual(self.save("").status_code, 302)
        self.assertEqual(self.save("short").status_code, 400)
        self.assertEqual(GalleryPassword.objects.get(gallery=self.gallery).encoded, encoded)
        self.assertEqual(self.save("", "private").status_code, 302)
        self.assertFalse(GalleryPassword.objects.filter(gallery=self.gallery).exists())
        self.assertEqual(self.save("").status_code, 400)
        self.assertEqual(self.client.post(self.unlock, {"gallery_password": self.secret}).status_code, 404)

    def test_limits_survive_cookie_changes_and_view_revocation(self):
        for _ in range(5):
            self.assertEqual(Client().post(self.unlock, {"gallery_password": "wrong"}).status_code, 403)
        self.assertEqual(Client().post(self.unlock, {"gallery_password": self.secret}).status_code, 429)
        self.policy.view_gallery = False
        self.policy.save()
        self.assertEqual(self.client.post(self.unlock, {"gallery_password": self.secret}).status_code, 404)

    def test_invitation_requires_both_identity_and_current_password(self):
        invitation = GalleryInvitation.objects.create(gallery=self.gallery, email="client@example.com",
                                                       client_name="Recipient")
        _, raw = AccessToken.issue(invitation)
        request = RequestFactory().get("/")
        request.user = User.objects.create_user(email=invitation.email, password="testpass", email_verified=True)
        request.session = self.client.session
        with self.assertRaises(Http404):
            _client_gallery_access(raw, request)
        self.client.post(self.unlock, {"gallery_password": self.secret})
        request.session = self.client.session
        self.assertEqual(_client_gallery_access(raw, request)[1].pk, invitation.pk)
        request.user.email = "other@example.com"
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            _client_gallery_access(raw, request)

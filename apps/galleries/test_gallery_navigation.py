from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from .navigation import gallery_account


class GalleryNavigationTests(SimpleTestCase):
    def test_anonymous_and_disabled_accounts_get_no_personal_data(self):
        for signed_in in (False, True):
            request = RequestFactory().get(reverse("galleries:gallery_account"))
            request.user = SimpleNamespace(is_authenticated=signed_in, can_login=False)
            response = gallery_account(request)
            self.assertEqual(response.status_code, 204)
            self.assertEqual(response.content, b"")
            self.assertIn("no-store", response["Cache-Control"])
            self.assertIn("Cookie", response["Vary"])

    def test_no_post_endpoint(self):
        request = RequestFactory().post(reverse("galleries:gallery_account"))
        self.assertEqual(gallery_account(request).status_code, 405)

from types import SimpleNamespace
from unittest.mock import patch

from django.template import Context, Engine
from django.test import RequestFactory, SimpleTestCase, override_settings

from apps.core.templatetags.social_preview import social_preview


@override_settings(ALLOWED_HOSTS=["testserver"], STATIC_URL="/static/")
class SocialPreviewResilienceTests(SimpleTestCase):
    def test_error_template_without_request_renders(self):
        engine = Engine(libraries={
            "social_preview": "apps.core.templatetags.social_preview",
        })
        template = engine.from_string(
            "{% load social_preview %}{% social_preview as social %}"
            "{{ social.title }}|{{ social.image }}|{{ social.url }}"
        )
        with patch("apps.core.templatetags.social_preview.static") as static:
            self.assertEqual(
                template.render(Context()),
                "LumisPixel — Create. Deliver. Grow.||",
            )
        static.assert_not_called()

    def test_missing_manifest_entry_does_not_break_page(self):
        request = RequestFactory().get("/", secure=True)
        with patch("apps.core.templatetags.social_preview.reverse", return_value="/"), patch(
            "apps.core.templatetags.social_preview.static",
            side_effect=ValueError("Missing staticfiles manifest entry"),
        ):
            result = social_preview({"request": request})
        self.assertEqual(result["image"], "")
        self.assertEqual(result["url"], "https://testserver/")

    @override_settings(PUBLIC_BASE_URL="")
    def test_gallery_cover_survives_missing_static_fallback(self):
        public_id = "510865ac-31ef-4bde-a649-d349dad3bbcd"
        path = f"/galleries/g/{public_id}/social/00000000-0000-4000-8000-000000000001.jpg"
        request = RequestFactory().get(f"/galleries/g/{public_id}/", secure=True)
        gallery = SimpleNamespace(
            name="Wedding", public_id=public_id, visibility="public", status="published",
            archived_at=None, deleted_at=None, expires_at=None,
            permissions=SimpleNamespace(view_gallery=True, share_gallery=True),
            cover_image=SimpleNamespace(url="/media/cover.jpg"),
        )
        with patch("apps.core.templatetags.social_preview._approved_path", return_value=path) as approved, patch(
            "apps.core.templatetags.social_preview.static",
            side_effect=ValueError("Missing staticfiles manifest entry"),
        ):
            result = social_preview({"request": request}, gallery)
            approved.assert_called_once_with(public_id)
            self.assertEqual(result["image"], "https://testserver" + path)
            self.assertTrue(result["rendition"])
            gallery.permissions.share_gallery = False
            restricted = social_preview({"request": request}, gallery)
            approved.assert_called_once_with(public_id)
            self.assertFalse(restricted["rendition"])
            self.assertNotIn("/media/", restricted["image"])
            self.assertNotEqual(result["image"], restricted["image"])

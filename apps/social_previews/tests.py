from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template import Context, Template
from django.template.loader import get_template, render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import PhotographerProfile, User
from apps.galleries.models import Gallery, GalleryPermission
from apps.galleries.storage import gallery_photo_storage

from .imaging import LIMIT, SIZE, render
from .links import gallery_url
from .models import Preview
from .service import collect, current, namespace, preview_path, refresh
from .tasks import generate, reconcile


def image_bytes():
    frame = Image.new("RGB", (2400, 630), "red")
    frame.paste("blue", (1200, 0, 2400, 630))
    out = BytesIO()
    exif = Image.Exif()
    exif[270] = "Private"
    frame.save(out, "JPEG", exif=exif)
    return out.getvalue()


class RenderTests(SimpleTestCase):
    def test_focal_crop(self):
        for x, channel in [(0, 0), (100, 2)]:
            data = render(BytesIO(image_bytes()), x=x, y=50, zoom=200, fit="cover", mark=None)
            self.assertLess(len(data), LIMIT)
            with Image.open(BytesIO(data)) as result:
                self.assertEqual(result.size, SIZE)
                self.assertGreater(result.getpixel((600, 300))[channel], 235)
                self.assertFalse(result.getexif())

    def test_noise_meets_budget(self):
        source = BytesIO()
        Image.effect_noise(SIZE, 150).save(source, "PNG")
        data = render(BytesIO(source.getvalue()), x=50, y=50, zoom=100, fit="contain", mark=("Photo", 5))
        self.assertLess(len(data), LIMIT)


@override_settings(SOCIAL_PREVIEWS_ENABLED=True, GALLERY_STORAGE_BACKEND="local")
class PreviewTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(override_settings(PRIVATE_MEDIA_ROOT=temp.name, MEDIA_ROOT=temp.name,
                                           STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                                                     "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}))
        user = User.objects.create_user(email="cover@example.com", password="testpass")
        owner = PhotographerProfile.objects.create(user=user, slug="test-social-cover")
        self.gallery = Gallery.objects.create(
            photographer=owner, name="Wedding", slug="test-social", status="published",
            visibility="public", published_at=timezone.now(),
            cover_image=SimpleUploadedFile("party.jpg", image_bytes(), content_type="image/jpeg"),
        )
        self.policy = GalleryPermission.objects.create(gallery=self.gallery, share_gallery=True, watermark="none")
        self.key = self.gallery.public_id
        self.storage = gallery_photo_storage()

    def test_device_asset_requires_current_mark_and_title(self):
        import json
        from contextlib import nullcontext
        from . import ss1_device as device
        from .models import SharingPreference

        self.gallery.name = device.SITE_TITLE
        self.gallery.save()
        with patch.object(device, "SUNSET", self.key), patch.object(device, "read_only", nullcontext), \
                self.settings(SS1_SITE_FIXTURE=True, B2_ENDPOINT_URL="https://example.invalid",
                              B2_SITE_BUCKET_NAME="test-site"), \
                patch("apps.social_previews.service.fixture_storage", return_value=self.storage), \
                patch("apps.social_previews.views.fixture_storage", return_value=self.storage):
            refresh(self.key)
            item = device.Selection(self.key, current(self.key).pk)
            data = json.loads(device.payload(item, None))
            self.assertEqual(data["path"], item.short_path)
            self.assertEqual(device.payload(item, data["version"]), b"")
            self.assertIsNone(device.payload(item, "stale"))
            SharingPreference.objects.create(gallery=self.gallery, show_title=False)
            self.assertIsNone(device.payload(item, data["version"]))
            self.assertIsNone(device.payload(item, None))

    def test_card_assets_follow_saved_policy_and_revision(self):
        import json
        from base64 import b64decode
        from types import SimpleNamespace

        from .cards import card_assets
        from .models import SharingPreference

        access = SimpleNamespace(membership=None)

        def get(query=None, scoped=lambda _: Gallery.objects.all()):
            request = RequestFactory().get("/", query or {})
            request.studio = self.gallery.photographer
            request.studio_access = access
            return card_assets(request, scoped, self.gallery.pk)

        self.assertEqual(get().status_code, 404)
        refresh(self.key)
        response = get()
        self.assertIn("no-store", response["Cache-Control"])
        payload = json.loads(response.content)
        self.assertEqual(payload["title"], "Wedding")
        with Image.open(BytesIO(b64decode(payload["jpeg"]))) as cover:
            self.assertEqual(cover.size, SIZE)
            self.assertFalse(cover.getexif())
        check = {"version": payload["version"]}
        self.assertEqual(get(check).status_code, 204)
        self.assertEqual(get({"version": "stale"}).status_code, 409)
        self.assertEqual(get(scoped=lambda _: Gallery.objects.none()).status_code, 404)
        access = SimpleNamespace(membership=1, allows_action=lambda _: False)
        self.assertEqual(get(check).status_code, 404)
        access = SimpleNamespace(membership=None)
        with self.settings(SOCIAL_PREVIEWS_ENABLED=False):
            self.assertEqual(get().status_code, 404)
        prefs = SharingPreference.objects.create(gallery=self.gallery, show_title=False)
        self.assertEqual(json.loads(get().content)["title"], "LumisPixel Gallery")
        self.assertEqual(get(check).status_code, 409)
        prefs.show_cover = False
        prefs.save()
        self.assertEqual(get().status_code, 404)
        self.assertEqual(get(check).status_code, 404)

    def test_card_access_revoked_during_read(self):
        from types import SimpleNamespace
        from .cards import card_assets
        from .views import image

        request = RequestFactory().get("/")
        request.studio = self.gallery.photographer
        request.studio_access = SimpleNamespace(membership=None)
        refresh(self.key)

        def revoke(*args):
            response = image(*args)
            GalleryPermission.objects.filter(pk=self.policy.pk).update(share_gallery=False)
            return response

        with patch("apps.social_previews.cards.image", side_effect=revoke):
            response = card_assets(request, lambda _: Gallery.objects.all(), self.gallery.pk)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.content)

    @patch("apps.social_previews.editor.studio_image", return_value="/studio-preview/")
    def test_editor_assets_are_private_and_scoped(self, cover):
        from types import SimpleNamespace
        from django.http import Http404
        from .editor import editor_assets

        request = RequestFactory().get("/")
        request.studio = self.gallery.photographer
        request.studio_access = SimpleNamespace(membership=None)
        response = editor_assets(request, self.gallery)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn(b"data:image/png;base64,", response.content)
        self.assertNotIn(b"party.jpg", response.content)
        request.studio_access = SimpleNamespace(membership=1, allows_action=lambda _: False)
        with self.assertRaises(Http404):
            editor_assets(request, self.gallery)
        request.studio_access = SimpleNamespace(membership=None)
        self.gallery.visibility = "private"
        with self.assertRaises(Http404):
            editor_assets(request, self.gallery)
        cover.assert_called_once()

    def test_card_release_gate_rechecks_each_saved_restriction(self):
        import json
        from types import SimpleNamespace
        from .cards import card_assets

        # Keep the expired case later than publication, as required by Gallery.
        Gallery.objects.filter(pk=self.gallery.pk).update(published_at=timezone.now() - timedelta(days=2))
        refresh(self.key)
        path = preview_path(self.key)

        def assets(params=None):
            request = RequestFactory().get("/", params or {})
            request.studio = self.gallery.photographer
            request.studio_access = SimpleNamespace(membership=None)
            return card_assets(request, lambda _: Gallery.objects.all(), self.gallery.pk)

        version = {"version": json.loads(assets().content)["version"]}
        # Final approval must not fetch the original, JPEG or logo again.
        with patch("apps.social_previews.cards.image", side_effect=AssertionError), \
                patch("apps.social_previews.service.gallery_photo_storage", side_effect=AssertionError):
            self.assertEqual(assets(version).status_code, 204)

        for row, field, value in (
            (self.gallery, "visibility", "private"),
            (self.gallery, "visibility", "password"),
            (self.gallery, "status", "draft"),
            (self.gallery, "archived_at", timezone.now()),
            (self.gallery, "deleted_at", timezone.now()),
            (self.gallery, "expires_at", timezone.now() - timedelta(days=1)),
            (self.policy, "view_gallery", False),
            (self.policy, "share_gallery", False),
            (self.policy, "watermark", "all"),
        ):
            with self.subTest(field=field, value=value):
                rows = type(row).objects.filter(pk=row.pk)
                rows.update(**{field: value})
                try:
                    for response in (assets(version), assets(), self.client.get(path)):
                        self.assertEqual(response.status_code, 404)
                        self.assertEqual(response.content, b"")
                        self.assertIn("no-store", response["Cache-Control"])
                finally:
                    rows.update(**{field: getattr(row, field)})
                self.assertEqual(assets(version).status_code, 204)

    def test_reconciliation_pages_once_and_stops_on_rollback(self):
        scope = namespace()
        orphan_ids = {uuid4() for _ in range(100)}
        Preview.objects.bulk_create([
            Preview(namespace=scope, gallery_uuid=key, revision="gone", ready=True)
            for key in orphan_ids
        ])
        Preview.objects.create(namespace="other", gallery_uuid=uuid4(), revision="outside", ready=True)
        with patch("apps.social_previews.tasks.generate.delay") as schedule, \
                patch.object(reconcile, "apply_async") as continuation, \
                patch("apps.social_previews.tasks.collect") as cleanup:
            reconcile.run()
            self.assertEqual(schedule.call_count, 100)
            continuation.assert_called_once()
            cursor = continuation.call_args.kwargs["args"][0]
            reconcile.run(after=cursor)
            self.assertEqual(schedule.call_count, 101)
            self.assertEqual({call.args[0] for call in schedule.call_args_list},
                             {str(key) for key in orphan_ids | {self.key}})
            with self.settings(SOCIAL_PREVIEWS_ENABLED=False):
                reconcile.run()
                self.assertEqual(refresh(self.key), "disabled")
            self.assertEqual(schedule.call_count, 101)
            continuation.assert_called_once()
            cleanup.assert_called_once_with()

    def test_generate_from_celery_string_uuid(self):
        self.assertEqual(generate.run(str(self.key)), "generated")
        row = current(self.key)
        self.assertIsNotNone(row)
        self.assertEqual(row.key, f"social-previews/v1/{self.key.hex}/{row.pk.hex}.jpg")
        self.assertTrue(self.storage.exists(row.key))
        self.assertEqual(generate.run(str(self.key)), "unchanged")
        self.assertEqual(Preview.objects.filter(gallery_uuid=self.key).count(), 1)

    def test_idempotent_current_only(self):
        self.assertEqual(refresh(self.key), "generated")
        self.assertEqual(refresh(self.key), "unchanged")
        self.assertEqual(Preview.objects.count(), 1)
        url = preview_path(self.key)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.get(url.replace(str(self.key), str(uuid4()))).status_code, 404)
        self.assertNotIn("party.jpg", url)

    def test_policy_revocation_precedes_cleanup(self):
        refresh(self.key)
        row = current(self.key)
        url = preview_path(self.key)
        GalleryPermission.objects.filter(pk=self.policy.pk).update(share_gallery=False)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(refresh(self.key), "unavailable")
        self.assertFalse(self.storage.exists(row.key))
        self.assertTrue(self.gallery.cover_image.storage.exists(self.gallery.cover_image.name))

    def test_recrop_retires_previous_version(self):
        refresh(self.key)
        old = current(self.key)
        url = preview_path(self.key)
        Gallery.objects.filter(pk=self.gallery.pk).update(cover_position_x=80)
        self.assertFalse(preview_path(self.key))
        self.assertEqual(refresh(self.key), "generated")
        self.assertNotEqual(preview_path(self.key), url)
        self.assertFalse(self.storage.exists(old.key))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_private_password_and_disabled(self):
        for visibility in ("private", "password"):
            Gallery.objects.filter(pk=self.gallery.pk).update(visibility=visibility)
            self.assertEqual(refresh(self.key), "unavailable")
        Gallery.objects.filter(pk=self.gallery.pk).update(visibility="public")
        refresh(self.key)
        url = preview_path(self.key)
        with override_settings(SOCIAL_PREVIEWS_ENABLED=False):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_missing_cover_no_automatic_selection(self):
        Gallery.objects.filter(pk=self.gallery.pk).update(cover_image="")
        self.assertEqual(refresh(self.key), "unavailable")

    def test_revoke_while_rendering(self):
        def revoke(*args, **kwargs):
            GalleryPermission.objects.filter(pk=self.policy.pk).update(share_gallery=False)
            return render(*args, **kwargs)
        with patch("apps.social_previews.service.render", side_effect=revoke):
            self.assertEqual(refresh(self.key), "superseded")
        self.assertFalse(Preview.objects.exists())

    def test_lost_object_repair(self):
        refresh(self.key)
        old = current(self.key)
        self.storage.delete(old.key)
        self.assertEqual(refresh(self.key), "generated")
        self.assertNotEqual(current(self.key).pk, old.pk)

    def test_interrupted_write_reaped_after_grace(self):
        with patch("apps.social_previews.service.gallery_photo_storage", return_value=self.storage), \
                patch.object(self.storage, "save", side_effect=OSError):
            with self.assertRaises(OSError):
                refresh(self.key)
        self.assertFalse(Preview.objects.get().ready)
        collect()
        self.assertTrue(Preview.objects.exists())
        Preview.objects.update(created=timezone.now() - timedelta(hours=3))
        collect()
        self.assertFalse(Preview.objects.exists())

    def test_reconcile_includes_orphan_and_live_gallery(self):
        orphan = uuid4()
        Preview.objects.create(namespace=namespace(), gallery_uuid=orphan, revision="gone", ready=True)
        with patch("apps.social_previews.tasks.generate.delay") as delay:
            reconcile.run()
        self.assertEqual({call.args[0] for call in delay.call_args_list}, {str(orphan), str(self.key)})
        self.assertEqual(refresh(orphan), "unavailable")
        self.assertFalse(Preview.objects.filter(gallery_uuid=orphan).exists())

    def test_signal_dispatch_after_commit(self):
        with patch("apps.social_previews.tasks.generate.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self.gallery.cover_zoom = 150
                self.gallery.save(update_fields=["cover_zoom"])
                delay.assert_not_called()
            delay.assert_called_once_with(str(self.key))

    def test_selected_photo_only_and_hide_immediately(self):
        from apps.galleries.models import GalleryPhoto
        from apps.galleries.photo_test_storage import isolate_photo_storage
        isolate_photo_storage(self)
        Gallery.objects.filter(pk=self.gallery.pk).update(cover_image="")
        photo = GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.gallery.photographer,
            file=SimpleUploadedFile("cover.jpg", image_bytes(), content_type="image/jpeg"),
            original_name="cover.jpg", is_cover=False, is_visible=True, status=GalleryPhoto.Status.COMPLETED,
        )
        self.assertEqual(refresh(self.key), "unavailable")
        photo.is_cover = True
        photo.save(update_fields=["is_cover"])
        self.assertEqual(refresh(self.key), "generated")
        url = preview_path(self.key)
        self.assertEqual(self.client.get(url).status_code, 200)
        photo.is_visible = False
        photo.save(update_fields=["is_visible"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_storage_failure_keeps_cleanup_receipt(self):
        refresh(self.key)
        row = current(self.key)
        GalleryPermission.objects.filter(pk=self.policy.pk).update(share_gallery=False)
        with patch("apps.social_previews.service.gallery_photo_storage", return_value=self.storage), \
                patch.object(self.storage, "delete", side_effect=OSError):
            with self.assertRaises(OSError):
                refresh(self.key)
        self.assertTrue(Preview.objects.filter(pk=row.pk, ready=False).exists())
        Preview.objects.update(created=timezone.now() - timedelta(hours=3))
        collect()
        self.assertFalse(self.storage.exists(row.key))
        self.assertFalse(Preview.objects.exists())

    @override_settings(GALLERY_STORAGE_BACKEND="b2", B2_ENDPOINT_URL="https://example.invalid",
                       B2_BUCKET_NAME="ss1-test", B2_REGION="test", B2_ACCESS_KEY_ID="fixture",
                       B2_SECRET_ACCESS_KEY="fixture", GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_b2_private_key_and_environment_isolation(self):
        row = Preview(gallery_uuid=self.key, namespace=namespace())
        backend = gallery_photo_storage()
        self.assertEqual(backend.default_acl, "private")
        self.assertEqual(backend.location, "private/dev")
        self.assertEqual(backend._normalize_name(row.key), "private/dev/" + row.key)
        self.assertEqual(backend._get_write_parameters(row.key)["ContentType"], "image/jpeg")
        with override_settings(GALLERY_STORAGE_ENVIRONMENT="prod"):
            self.assertNotEqual(namespace(), row.namespace)

    def card(self):
        request = RequestFactory().get("/galleries/access/secret-invite/?q=private-search")
        return render_to_string("partials/gallery_social_preview.html", {"gallery": self.gallery, "request": request})

    @override_settings(PUBLIC_BASE_URL="https://photos.example/")
    def test_design_heads_share_one_canonical_and_one_versioned_jpeg(self):
        refresh(self.key)
        request = RequestFactory().get("/galleries/access/secret-invite/?q=private-search")
        stable = "https://photos.example" + reverse("galleries:stable_gallery_access", args=[self.key])
        image = "https://photos.example" + preview_path(self.key)
        self.assertEqual(gallery_url(request, self.key), stable)
        for design in ("designs/story", "designs/standard_filterable", "designs/masonry",
                       "designs/cinematic", "client_gallery"):
            with self.subTest(design=design):
                source = get_template(f"galleries/{design}.html").template.source
                head, end, _ = source.partition("</head>")
                self.assertTrue(end)
                with patch("apps.social_previews.service.gallery_photo_storage", side_effect=AssertionError):
                    html = Template(head).render(Context({
                        "gallery": self.gallery, "request": request, "can_share_gallery": True,
                        "stable_gallery_url": stable,
                    }))
                self.assertEqual(html.count('property="og:image"'), 1)
                self.assertIn(f'<link rel="canonical" href="{stable}">', html)
                self.assertIn(f'property="og:url" content="{stable}"', html)
                self.assertIn('property="og:title" content="Wedding"', html)
                self.assertIn(f'property="og:image" content="{image}"', html)
                self.assertIn(f'property="og:image:secure_url" content="{image}"', html)
                self.assertIn(f'name="twitter:image" content="{image}"', html)
                for key, value in (("type", "image/jpeg"), ("width", "1200"), ("height", "630")):
                    self.assertIn(f'property="og:image:{key}" content="{value}"', html)
                for denied in ("secret-invite", "private-search", "og:description", "twitter:description",
                               "party.jpg", "signature="):
                    self.assertNotIn(denied, html)

    def test_metadata_revision_turnover(self):
        refresh(self.key)
        stale = preview_path(self.key)
        self.gallery.name = 'A & B "Wedding" <party>'
        self.gallery.save(update_fields=["name"])
        html = self.card()
        self.assertIn("A &amp; B &quot;Wedding&quot; &lt;party&gt;", html)
        self.assertNotIn(stale, html)
        self.assertNotIn("og:image:width", html)
        refresh(self.key)
        self.assertIn(preview_path(self.key), self.card())
        self.assertNotIn(stale, self.card())

    def test_protected_cards_do_not_lookup_receipts(self):
        refresh(self.key)
        for visibility in ("private", "password"):
            self.gallery.visibility = visibility
            with patch("apps.social_previews.service.preview_path", side_effect=AssertionError):
                html = self.card()
            self.assertIn('property="og:title" content="LumisPixel Gallery"', html)
            for denied in ("Wedding", "/social/" + str(current(self.key).pk), "secret-invite", "private-search"):
                self.assertNotIn(denied, html)

    def test_sharing_disabled_hides_public_title(self):
        self.policy.share_gallery = False
        self.policy.save(update_fields=["share_gallery"])
        self.gallery.refresh_from_db()
        html = self.card()
        self.assertNotIn("Wedding", html)
        self.assertNotIn("og:image:width", html)

    @override_settings(SOCIAL_PREVIEWS_ENABLED=False)
    def test_flag_off_keeps_static_art_without_receipt_io(self):
        with patch("apps.social_previews.service.preview_path", side_effect=AssertionError):
            html = self.card()
        self.assertIn("hero-ai-photography-platform-mobile-share-v1.jpg", html)
        self.assertIn('property="og:title" content="Wedding"', html)
        self.assertNotIn("og:image:width", html)

    def test_receipt_query_failure_uses_static_card(self):
        from django.db import DatabaseError
        with patch("apps.social_previews.service.preview_path", side_effect=DatabaseError), \
                self.assertLogs("apps.core.templatetags.social_preview", level="ERROR"):
            self.assertIn("hero-ai-photography-platform-mobile-share-v1.jpg", self.card())

    @override_settings(PUBLIC_BASE_URL="http://photos.example/")
    def test_nonlocal_canonical_forces_https(self):
        request = RequestFactory().get("/untrusted/?access=token")
        self.assertEqual(gallery_url(request, self.key),
                         "https://photos.example" + reverse("galleries:stable_gallery_access", args=[self.key]))

    @override_settings(PUBLIC_BASE_URL="https://photos.example")
    def test_card_links_to_receipt_without_storage_or_token_redirect(self):
        from urllib.parse import urlsplit
        refresh(self.key)
        image = "https://photos.example" + preview_path(self.key)
        self.assertIn(f'property="og:image" content="{image}"', self.card())
        response = self.client.get(urlsplit(image).path)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Location", response)
        with Image.open(BytesIO(response.content)) as jpeg:
            self.assertEqual(jpeg.format, "JPEG")
            self.assertEqual(jpeg.size, SIZE)

    def test_missing_static_manifest_never_emits_empty_image(self):
        with patch("apps.core.templatetags.social_preview.static", side_effect=ValueError):
            html = self.card()
        self.assertNotIn('property="og:image"', html)
        self.assertNotIn('name="twitter:image"', html)
        self.assertIn('property="og:title" content="Wedding"', html)

    def test_cover_revocation_preserves_title_and_rejects_old_url(self):
        from .models import SharingPreference

        refresh(self.key)
        url = preview_path(self.key)
        self.assertTrue(url)
        SharingPreference.objects.create(gallery=self.gallery, show_cover=False)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertIn("Wedding", self.card())
        self.assertNotIn(url, self.card())

    def test_title_hidden_even_in_cover_alt(self):
        from .models import SharingPreference

        SharingPreference.objects.create(gallery=self.gallery, show_title=False)
        refresh(self.key)
        html = self.card()
        self.assertIn("og:image:width", html)
        self.assertNotIn("Wedding", html)

    def settings_request(self, values=None, *, editable=True, scoped=None):
        from types import SimpleNamespace

        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.http import HttpResponse
        from django.middleware.csrf import get_token

        from .preferences import sharing_settings

        factory = RequestFactory()
        req = factory.get("/") if values is None else factory.post("/", values)
        req.studio = self.gallery.photographer
        req.user = req.studio.user
        req.session = {}
        req._messages = FallbackStorage(req)
        req.studio_access = SimpleNamespace(membership=object(), allows_action=lambda action: editable)
        context = {}

        def partial(request, template, data, status):
            # Render only the form. The permission stub is not a workspace navigation membership.
            token = get_token(request)
            html = render_to_string("photographer_workspace/galleries/sharing_form.html",
                                    {**data, "csrf_token": token})
            self.assertIn(f'name="csrfmiddlewaretoken" value="{token}"', html)
            return HttpResponse(html, status=status)

        with patch("apps.social_previews.preferences.render", side_effect=partial):
            result = sharing_settings(req, Gallery.objects.get(pk=self.gallery.pk), context,
                                      Gallery.objects.all() if scoped is None else scoped)
        return result, context

    def test_private_settings_get_is_generic_and_read_only(self):
        from .models import SharingPreference

        Gallery.objects.filter(pk=self.gallery.pk).update(visibility="private")
        response, context = self.settings_request(editable=False)
        self.assertFalse(SharingPreference.objects.exists())
        self.assertFalse(context["cover"])
        self.assertContains(response, "LumisPixel Gallery")
        self.assertNotContains(response, "Save changes")
        self.assertIn("no-store", response["Cache-Control"])

    def test_save_and_stale_form(self):
        from .models import SharingPreference

        _, state = self.settings_request()
        data = {"action": "save_sharing", "revision": state["revision"], "show_title": "on",
                "watermark": "all", "visibility": "private"}
        self.assertEqual(self.settings_request(data)[0].status_code, 302)
        self.policy.refresh_from_db()
        self.gallery.refresh_from_db()
        self.assertFalse(self.policy.share_gallery)
        self.assertEqual(self.policy.watermark, "none")
        self.assertEqual(self.gallery.visibility, "public")
        prefs = SharingPreference.objects.get(gallery=self.gallery)
        self.assertTrue(prefs.show_title)
        self.assertFalse(prefs.show_cover)
        self.assertFalse(prefs.allow_photo_sharing)
        self.assertEqual(self.settings_request(dict(data, share_gallery="on"))[0].status_code, 409)
        self.policy.refresh_from_db()
        self.assertFalse(self.policy.share_gallery)

    def test_permission_and_assignment_rechecked(self):
        from django.core.exceptions import PermissionDenied
        from django.http import Http404

        data = {"action": "save_sharing"}
        with self.assertRaises(PermissionDenied):
            self.settings_request(data, editable=False)
        with self.assertRaises(Http404):
            self.settings_request(data, scoped=Gallery.objects.none())

    def test_denied_download_cannot_be_overridden(self):
        self.policy.download_images = False
        self.policy.save()
        _, state = self.settings_request()
        self.assertFalse(state["downloads_enabled"])
        data = {"action": "save_sharing", "revision": state["revision"], "allow_photo_sharing": "on"}
        self.assertEqual(self.settings_request(data)[0].status_code, 400)

    def test_failed_activity_rolls_back_both_writes(self):
        from .models import SharingPreference

        _, state = self.settings_request()
        with patch("apps.social_previews.preferences.log_gallery_activity", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.settings_request({"action": "save_sharing", "revision": state["revision"]})
        self.policy.refresh_from_db()
        self.assertTrue(self.policy.share_gallery)
        self.assertFalse(SharingPreference.objects.exists())

    def test_protected_gate_has_no_gallery_or_invitation_details(self):
        from apps.galleries.access_views import stable_gallery_access

        outsider = User.objects.create_user(email="uninvited@example.com", password="testpass")
        path = reverse("galleries:stable_gallery_access", args=[self.key])
        for visibility in ("private", "password"):
            with self.subTest(visibility=visibility):
                Gallery.objects.filter(pk=self.gallery.pk).update(visibility=visibility)
                request = RequestFactory().get(path, {"token": "never-echo-this"})
                request.user = outsider
                request.session = self.client.session
                with patch("apps.social_previews.service.preview_path", side_effect=AssertionError):
                    response = stable_gallery_access(request, self.key)
                self.assertContains(response, "Protected gallery")
                self.assertIn("no-store", response["Cache-Control"])
                for secret in ("Wedding", "party.jpg", "never-echo-this", "cover@example.com"):
                    self.assertNotContains(response, secret)

    def test_short_link_protected_gate_keeps_metadata_private(self):
        from django.urls import resolve
        from .links import gallery_code

        outsider = User.objects.create_user(email="short-outsider@example.com", password="testpass")
        path = "/g/" + gallery_code(self.key)
        route = resolve(path)
        for visibility in ("private", "password"):
            with self.subTest(visibility=visibility):
                Gallery.objects.filter(pk=self.gallery.pk).update(visibility=visibility)
                request = RequestFactory().get(path, {"token": "never-echo-this"})
                request.user = outsider
                request.session = self.client.session
                with patch("apps.social_previews.service.preview_path", side_effect=AssertionError):
                    response = route.func(request, **route.kwargs)
                self.assertContains(response, "Protected gallery")
                self.assertIn("no-store", response["Cache-Control"])
                for secret in ("Wedding", "party.jpg", "never-echo-this", "cover@example.com"):
                    self.assertNotContains(response, secret)

    def test_metadata_query_budget_and_no_image_io(self):
        from .service import galleries

        refresh(self.key)
        self.gallery = galleries().get(pk=self.gallery.pk)
        # Receipt plus live gallery policy. No source reads or Pillow work in HTML.
        with patch("apps.social_previews.service.gallery_photo_storage", side_effect=AssertionError), \
                patch("PIL.Image.open", side_effect=AssertionError):
            # TestCase has an outer transaction, so the receipt lookup uses a savepoint.
            with self.assertNumQueries(4) as queries:
                html = self.card()
            self.assertEqual([q["sql"].split()[0].upper() for q in queries],
                             ["SAVEPOINT", "SELECT", "SELECT", "RELEASE"])
            self.assertIn("og:image:width", html)
            with override_settings(SOCIAL_PREVIEWS_ENABLED=False), self.assertNumQueries(0):
                self.assertNotIn("og:image:width", self.card())
            self.gallery.visibility = "private"
            with self.assertNumQueries(0):
                self.assertNotIn("Wedding", self.card())

    def test_version_cannot_be_reused_on_different_gallery(self):
        refresh(self.key)
        version = Preview.objects.get(ready=True, gallery_uuid=self.key).pk
        url = reverse("galleries:social_preview", args=[uuid4(), version])
        with patch("apps.social_previews.views.gallery_photo_storage", side_effect=AssertionError):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 404)
        self.assertIn("no-store", response["Cache-Control"])

    def test_cover_revoked_during_storage_read(self):
        refresh(self.key)
        url = preview_path(self.key)
        original = self.storage.open

        def revoke(*args, **kwargs):
            handle = original(*args, **kwargs)
            Gallery.objects.filter(pk=self.gallery.pk).update(visibility="private")
            return handle

        with patch("apps.social_previews.views.gallery_photo_storage") as storage:
            storage.return_value.open.side_effect = revoke
            response = self.client.get(url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.content, b"")
        self.assertIn("no-store", response["Cache-Control"])

    def test_roll_back_previews_without_releasing_cached_receipt(self):
        refresh(self.key)
        url = preview_path(self.key)
        with override_settings(SOCIAL_PREVIEWS_ENABLED=False):
            with self.assertNumQueries(0):
                self.assertEqual(preview_path(self.key), "")
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertNotIn(url, self.card())
        self.assertEqual(preview_path(self.key), url)

    @override_settings(PUBLIC_BASE_URL="https://lumispixel.example")
    def test_preflight_with_real_metadata_and_rendition(self):
        from .ss1_preflight import check

        self.gallery.name = "Alex & Sam – Sunset"
        self.gallery.save(update_fields=["name"])
        refresh(self.key)
        url = gallery_url(RequestFactory().get("/"), self.key)
        path = preview_path(self.key)
        self.assertTrue(path)
        head = self.card()

        def read(target, mime, limit):
            if mime == "text/html":
                self.assertEqual(target, url)
                return f"<html><head>{head}</head></html>".encode()
            self.assertEqual(target, "https://lumispixel.example" + path)
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], mime)
            self.assertLess(len(response.content), limit)
            return response.content

        report = check(url, self.gallery.name, read=read)
        self.assertEqual(report["device_acceptance"], "pending")
        self.assertNotIn(self.gallery.name, str(report))
        self.assertNotIn(str(self.key), str(report))
        for extra in ('<meta property="og:title" content="Duplicate">',
                      '<meta property="og:description" content="Unwanted">'):
            head = self.card() + extra
            with self.assertRaises(ValueError):
                check(url, self.gallery.name, read=read)
        head = self.card().replace(path, "/galleries/access/secret/")
        with self.assertRaises(ValueError):
            check(url, self.gallery.name, read=read)

    def test_preflight_rejects_invitation_links_before_fetch(self):
        from .ss1_preflight import check

        def unexpected(*args):
            self.fail("Invalid input triggered a request")

        base = f"https://lumispixel.example/galleries/g/{self.key}/"
        for url in (base + "?token=test", base + "#photo", base.replace("https:", "http:"),
                    base.replace("/g/", "/access/"), base.replace("https://", "https://user@")):
            with self.subTest(url=url), self.assertRaises(ValueError):
                check(url, "Example", read=unexpected)

    @override_settings(PUBLIC_BASE_URL="https://ss1-fixture.trycloudflare.com")
    def test_stage_pinned_card_and_revocation(self):
        from contextlib import nullcontext

        from .ss1_preflight import check
        from .ss1_stage import Selection, gateway
        from .test_ss1_stage import invoke

        refresh(self.key)
        row = current(self.key)
        item = Selection(self.key, row.pk)
        host = "ss1-fixture.trycloudflare.com"
        origin = "https://" + host
        app = gateway(item, origin)

        def read(url, mime, limit):
            self.assertTrue(url.startswith(origin + "/"))
            status, headers, data = invoke(app, url[len(origin):], host)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"].split(";")[0], mime)
            self.assertLess(len(data), limit)
            return data

        # TestCase already owns the connection. Exercise the live policy and storage views inside it.
        with patch("apps.social_previews.ss1_stage.read_only", return_value=nullcontext()):
            result = check(origin + item.path, self.gallery.name, read=read)
            self.assertEqual(result["cover_version"], str(row.pk))
            short = check(origin + item.short_path, self.gallery.name, read=read)
            self.assertEqual(short["cover_sha256"], result["cover_sha256"])
            Gallery.objects.filter(pk=self.gallery.pk).update(visibility="private")
            for path in (item.path, item.short_path, item.cover):
                self.assertEqual(invoke(app, path, host)[0], 404)

    def test_ss1_operator_generates_and_reuses_verified_preview(self):
        from contextlib import nullcontext

        from .ss1_prepare import candidates, prepare

        self.assertEqual(candidates(), [{"gallery": str(self.key), "title": "Wedding",
                                         "cover_ready_for_generation": True}])
        with patch("apps.social_previews.ss1_prepare.read_only", return_value=nullcontext()), \
                patch("builtins.print") as output:
            selection = prepare(self.key, "Wedding")
            self.assertEqual(selection, prepare(self.key, "Wedding"))
            self.assertIn("Verified generated JPEG", str(output.call_args_list))
            self.assertIn("Verified unchanged JPEG", str(output.call_args_list))
        self.assertEqual(Preview.objects.count(), 1)
        self.assertEqual(selection.cover, preview_path(self.key))

    def test_ss1_operator_never_publishes_private_or_unconfirmed_gallery(self):
        from contextlib import nullcontext

        from .ss1_prepare import candidates, prepare

        with patch("apps.social_previews.ss1_prepare.read_only", return_value=nullcontext()), \
                patch("apps.social_previews.service.refresh", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                prepare(self.key, "Wrong gallery")
            Gallery.objects.filter(pk=self.gallery.pk).update(visibility="private")
            self.assertEqual(candidates(), [])
            with self.assertRaises(ValueError):
                prepare(self.key, self.gallery.name)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.visibility, "private")
        self.assertFalse(Preview.objects.exists())

    def test_ss1_operator_refuses_corrupt_readback(self):
        from contextlib import nullcontext
        from django.http import HttpResponse

        from .ss1_prepare import prepare

        with patch("apps.social_previews.ss1_prepare.read_only", return_value=nullcontext()), \
                patch("apps.social_previews.views.image", return_value=HttpResponse(status=404)), \
                self.assertRaises(ValueError):
            prepare(self.key, self.gallery.name)

    @override_settings(SS1_SITE_FIXTURE=True, B2_SITE_BUCKET_NAME="lumispixel-dev-site-media",
                       B2_ENDPOINT_URL="https://example.invalid", B2_BUCKET_NAME="",
                       GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_site_fixture_uses_only_site_storage_for_preview(self):
        from django.core.files.storage import InMemoryStorage
        from .ss1_prepare import candidates
        from .ss1_stage import SITE_TITLE

        site = InMemoryStorage()
        with patch("apps.core.upload_storage.UploadB2Storage", return_value=site) as backend, \
                patch("apps.social_previews.service.gallery_photo_storage", side_effect=AssertionError), \
                patch("apps.social_previews.views.gallery_photo_storage", side_effect=AssertionError):
            self.assertEqual(candidates(), [])
            self.assertEqual(refresh(self.key), "unavailable")
            Gallery.objects.filter(pk=self.gallery.pk).update(name=SITE_TITLE)
            self.assertEqual(refresh(self.key), "generated")
            row = current(self.key)
            self.assertTrue(site.exists(row.key))
            self.assertFalse(self.storage.exists(row.key))
            url = preview_path(self.key)
            self.assertEqual(self.client.get(url).status_code, 200)
            backend.assert_called_with(site=True)
            with override_settings(SS1_SITE_FIXTURE=False):
                self.assertIsNone(current(self.key))
            Gallery.objects.filter(pk=self.gallery.pk).update(cover_image="")
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_social_mark_save_revisions_and_protection(self):
        from .models import SharingPreference
        from .watermarks import social_mark

        refresh(self.key)
        previous = preview_path(self.key)
        _, state = self.settings_request()
        data = dict(action="save_access", sharing_revision=state["revision"], share_gallery="on",
                    show_cover="on", show_title="on", watermark="preview", social_style="text",
                    social_position="br", social_size="large", social_opacity="60")
        for invalid in ({"social_opacity": "0"}, {"social_style": "none"}, {"social_style": "logo"},
                        {"social_size": "huge"}, {"social_position": "bad"}, {"watermark": "all"},
                        {"social_style": ["text", "none"]}):
            self.assertEqual(self.submit_access({**data, **invalid}).status_code, 400)
        self.assertFalse(SharingPreference.objects.filter(gallery=self.gallery).exists())
        self.assertEqual(self.submit_access(data).status_code, 302)
        self.assertEqual(self.submit_access(data).status_code, 409)
        self.assertEqual(self.client.get(previous).status_code, 404)
        self.assertEqual(refresh(self.key), "generated")
        active_path = preview_path(self.key)
        self.assertNotEqual(previous, active_path)
        self.assertEqual(self.client.get(active_path).status_code, 200)
        prefs = SharingPreference.objects.get(gallery=self.gallery)
        self.assertEqual(prefs.social_watermark["opacity"], 60)
        prefs.social_watermark["position"] = "tl"
        prefs.save()
        self.assertEqual(self.client.get(active_path).status_code, 404)
        gallery = Gallery.objects.get(pk=self.gallery.pk)
        self.assertEqual(social_mark(gallery, gallery.permissions, preview=True).position, "tl")
        gallery.permissions.watermark = "all"
        from apps.galleries.sharing_policy import export_mark
        self.assertEqual(social_mark(gallery, gallery.permissions), export_mark(gallery, gallery.permissions))

    def test_inherit_does_not_replace_existing_preview(self):
        from .models import SharingPreference
        from .watermarks import DEFAULTS

        refresh(self.key)
        before = preview_path(self.key)
        SharingPreference.objects.create(gallery=self.gallery, social_watermark=DEFAULTS)
        self.assertEqual(refresh(self.key), "unchanged")
        self.assertEqual(preview_path(self.key), before)

    def submit_access(self, data):
        from types import SimpleNamespace
        from django.contrib.messages.storage.fallback import FallbackStorage
        from .preferences import save_access

        request = RequestFactory().post("/", data)
        request.studio = self.gallery.photographer
        request.user = request.studio.user
        request.session = {}
        request._messages = FallbackStorage(request)
        request.studio_access = SimpleNamespace(membership=None)
        return save_access(request, self.gallery, Gallery.objects.filter(pk=self.gallery.pk))

    def test_inline_access_and_sharing_save_once_and_reject_stale_form(self):
        from .models import SharingPreference

        _, state = self.settings_request()
        data = {"action": "save_access", "sharing_revision": state["revision"],
                "view_gallery": "on", "download_images": "on", "allow_photo_sharing": "on",
                "show_cover": "on", "visibility": "private", "watermark": "preview"}
        response = self.submit_access(data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "?tab=client-access")
        self.gallery.refresh_from_db()
        self.policy.refresh_from_db()
        self.assertEqual(self.gallery.visibility, "private")
        self.assertEqual(self.policy.watermark, "preview")
        self.assertFalse(self.policy.share_gallery)
        prefs = SharingPreference.objects.get(gallery=self.gallery)
        self.assertFalse(prefs.show_title)
        self.assertTrue(prefs.show_cover)
        self.assertTrue(prefs.allow_photo_sharing)
        self.assertEqual(self.submit_access(dict(data, visibility="public")).status_code, 409)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.visibility, "private")

    def test_inline_invalid_download_and_audit_failure_rollback(self):
        from .models import SharingPreference

        _, state = self.settings_request()
        data = {"action": "save_access", "sharing_revision": state["revision"],
                "visibility": "private", "allow_photo_sharing": "on"}
        self.assertEqual(self.submit_access(data).status_code, 400)
        with patch("apps.social_previews.preferences.log_gallery_activity", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.submit_access(dict(data, download_images="on"))
        self.gallery.refresh_from_db()
        self.policy.refresh_from_db()
        self.assertEqual(self.gallery.visibility, "public")
        self.assertTrue(self.policy.share_gallery)
        self.assertFalse(SharingPreference.objects.exists())

    def test_access_save_preserves_view_restrictions_and_disabled_preview_choices(self):
        from .models import SharingPreference

        prefs = SharingPreference.objects.create(gallery=self.gallery, show_cover=True, show_title=True)
        for allowed in (True, False):
            self.policy.view_gallery = allowed
            self.policy.save(update_fields=["view_gallery"])
            _, state = self.settings_request()
            data = {"action": "save_access", "sharing_revision": state["revision"]}
            if not allowed:
                data["view_gallery"] = "on"
            self.assertEqual(self.submit_access(data).status_code, 302)
            self.policy.refresh_from_db()
            prefs.refresh_from_db()
            self.assertEqual(self.policy.view_gallery, allowed)
            self.assertFalse(self.policy.share_gallery)
            self.assertTrue(prefs.show_cover and prefs.show_title)

    def test_workspace_initialization_is_conservative_and_idempotent(self):
        from apps.galleries.sharing_policy import initialize_access, public_preview

        gallery = Gallery.objects.create(photographer=self.gallery.photographer, name="New",
                                         slug="new-access", status="published", visibility="public",
                                         published_at=timezone.now())
        policy = initialize_access(gallery)
        self.assertFalse(policy.download_images)
        self.assertFalse(policy.share_gallery)
        self.assertFalse(public_preview(Gallery.objects.get(pk=gallery.pk)))
        policy.view_gallery = False
        policy.save(update_fields=["view_gallery", "updated_at"])
        same = initialize_access(gallery)
        self.assertEqual(same.pk, policy.pk)
        self.assertEqual(same.updated_at, policy.updated_at)
        self.assertFalse(same.view_gallery)
        self.assertTrue(initialize_access(self.gallery).share_gallery)

    def test_missing_policy_read_is_pending_until_explicit_first_save(self):
        from apps.galleries.sharing_policy import public_preview
        from .models import SharingPreference

        self.policy.delete()
        response, state = self.settings_request()
        self.assertContains(response, "Save client permissions")
        self.assertFalse(state["policy"].share_gallery)
        self.assertFalse(state["downloads_enabled"])
        self.assertFalse(state["eligible"])
        self.assertFalse(state["cover"])
        self.assertFalse(public_preview(state["gallery"]))
        self.assertNotContains(self.settings_request(editable=False)[0], "Save client permissions")
        self.assertFalse(GalleryPermission.objects.filter(gallery=self.gallery).exists())
        self.assertFalse(SharingPreference.objects.filter(gallery=self.gallery).exists())
        data = {"action": "save_access", "sharing_revision": state["revision"], "visibility": "public"}
        self.assertEqual(self.submit_access(data).status_code, 302)
        self.assertEqual(self.submit_access(dict(data, share_gallery="on")).status_code, 409)
        response, saved = self.settings_request()
        self.assertNotContains(response, "Save client permissions")
        self.assertFalse(saved["policy"].share_gallery)
        self.assertFalse(saved["policy"].download_images)

    def test_first_save_can_explicitly_enable_preview_and_rolls_back_on_error(self):
        from apps.galleries.sharing_policy import public_preview
        from .models import SharingPreference

        self.policy.delete()
        _, state = self.settings_request()
        data = {"action": "save_access", "sharing_revision": state["revision"], "visibility": "public",
                "share_gallery": "on", "show_title": "on", "show_cover": "on"}
        with patch("apps.social_previews.preferences.log_gallery_activity", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.submit_access(data)
        self.assertFalse(GalleryPermission.objects.filter(gallery=self.gallery).exists())
        self.assertFalse(SharingPreference.objects.filter(gallery=self.gallery).exists())
        self.assertEqual(self.submit_access(data).status_code, 302)
        self.assertTrue(public_preview(Gallery.objects.get(pk=self.gallery.pk)))


class ShortGalleryURLTests(SimpleTestCase):
    @override_settings(PUBLIC_BASE_URL="http://photos.example")
    def test_branded_link_round_trip_and_invitation_isolation(self):
        from uuid import UUID
        from .links import decode_gallery_code, gallery_code, share_url

        request = RequestFactory().get("/galleries/access/secret/?token=secret&photo=1")
        for key in [UUID(int=0), UUID(int=2**128 - 1), uuid4()]:
            code = gallery_code(key)
            self.assertRegex(code, r"^[A-Za-z0-9_-]{22}$")
            self.assertEqual(decode_gallery_code(code), key)
            self.assertEqual(share_url(request, key), "https://photos.example/g/" + code)
            self.assertEqual(share_url(request, str(key)), share_url(request, key))

    def test_malformed_aliases_do_not_reach_access_handler(self):
        with patch("apps.galleries.access_views.stable_gallery_access") as gate:
            for bad in ("x", "A" * 21 + "B", "A" * 23, "A" * 21 + "="):
                with self.subTest(code=bad):
                    response = self.client.get("/g/" + bad)
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.content, b"Not found")
                    self.assertEqual(response["Content-Type"], "text/plain")
                    self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(self.client.post("/g/" + "A" * 22).status_code, 405)
            gate.assert_not_called()

    def test_alias_dispatches_to_same_gate_without_redirect(self):
        from django.http import HttpResponse
        from .links import gallery_code

        key = uuid4()
        with patch("apps.galleries.access_views.stable_gallery_access", return_value=HttpResponse("ok")) as gate:
            response = self.client.get("/g/" + gallery_code(key), {"photo": "7"})
        self.assertContains(response, "ok")
        self.assertIn("no-store", response["Cache-Control"])
        gate.assert_called_once_with(response.wsgi_request, key)
        self.assertEqual(response.wsgi_request.GET["photo"], "7")


class SocialMarkRenderingTests(SimpleTestCase):
    def test_text_position_repeat_and_logo(self):
        from .watermarks import SocialMark, apply_mark

        mark = SocialMark("Studio", 1, "text", "br", "medium", 75, "")
        image = Image.new("RGB", SIZE)
        apply_mark(image, mark)
        x, y, _, _ = image.getbbox()
        self.assertGreater(x, 600)
        self.assertGreater(y, 315)
        repeated = Image.new("RGB", SIZE)
        apply_mark(repeated, mark._replace(style="repeat", density=3))
        self.assertIsNotNone(repeated.crop((0, 0, 400, 210)).getbbox())
        self.assertIsNotNone(repeated.crop((800, 420, 1200, 630)).getbbox())
        payload = BytesIO()
        Image.new("RGBA", (100, 40), "red").save(payload, "PNG")
        with patch("apps.accounts.models.PhotographerProfile._meta.get_field") as field:
            field.return_value.storage.open.return_value = BytesIO(payload.getvalue())
            logo = Image.new("RGB", SIZE)
            apply_mark(logo, mark._replace(style="logo", logo="profile.png", position="center"))
            self.assertEqual(logo.getpixel((600, 315)), (191, 0, 0))
            field.return_value.storage.open.return_value = BytesIO(b"corrupt")
            fallback = Image.new("RGB", SIZE)
            apply_mark(fallback, mark._replace(style="logo", logo="profile.png"))
            self.assertEqual(image.tobytes(), fallback.tobytes())

    def test_no_mark_only_when_permitted_and_missing_logo_uses_text(self):
        from types import SimpleNamespace
        from .watermarks import apply_mark, social_mark

        prefs = SimpleNamespace(social_watermark={"style": "none"})
        gallery = SimpleNamespace(photographer=SimpleNamespace(business_name="Studio"),
                                  sharing_preferences=prefs)
        policy = SimpleNamespace(watermark="none", watermark_density=3)
        self.assertIsNone(social_mark(gallery, policy, preview=True))
        policy.watermark = "preview"
        self.assertEqual(social_mark(gallery, policy, preview=True), ("Studio", 3))
        self.assertIsNone(social_mark(gallery, policy))
        prefs.social_watermark = {"style": "logo"}
        frame = Image.new("RGB", SIZE)
        apply_mark(frame, social_mark(gallery, policy, preview=True))
        self.assertIsNotNone(frame.getbbox())

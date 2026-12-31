"""IP4 bounded rendering and permission regression contracts."""
import json
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase, override_settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import PhotographerProfile
from apps.dashboard.test_dashboard import make_user
from apps.galleries.models import (
    AccessToken, Album, AlbumPhoto, Gallery, GalleryAnalyticsEvent, GalleryInvitation,
    GalleryPermission, GalleryPhoto, GalleryPhotoComment, GallerySettings,
)
from apps.galleries.tests import TEST_MEDIA_DELIVERY_SETTINGS


@override_settings(**TEST_MEDIA_DELIVERY_SETTINGS)
class GalleryPagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("ip4-owner@example.com")
        cls.studio = PhotographerProfile.objects.create(
            user=cls.owner, slug="ip4-owner", onboarding_completed=True,
        )
        cls.gallery = Gallery.objects.create(
            photographer=cls.studio, name="Large gallery", slug="ip4-gallery",
            status=Gallery.Status.PUBLISHED, visibility=Gallery.Visibility.PUBLIC,
        )
        cls.photos = GalleryPhoto.objects.bulk_create([
            GalleryPhoto(gallery=cls.gallery, photographer=cls.studio,
                file=f"galleries/{cls.studio.pk}/{cls.gallery.pk}/originals/{i:03}.jpg",
                original_name=f"photo-{i:03}.jpg", status=GalleryPhoto.Status.COMPLETED)
            for i in range(65)
        ])
        cls.album = Album.objects.create(gallery=cls.gallery, name="All album", visibility=Album.Visibility.PUBLIC)
        AlbumPhoto.objects.bulk_create([AlbumPhoto(album=cls.album, photo=photo) for photo in cls.photos])
        cls.last_album = Album.objects.create(gallery=cls.gallery, name="Last album", visibility=Album.Visibility.PUBLIC)
        AlbumPhoto.objects.create(album=cls.last_album, photo=cls.photos[-1])
        cls.hidden_album = Album.objects.create(gallery=cls.gallery, name="Hidden album", visibility=Album.Visibility.HIDDEN)
        AlbumPhoto.objects.create(album=cls.hidden_album, photo=cls.photos[-1])
        cls.other_user = make_user("ip4-other@example.com")
        cls.other = PhotographerProfile.objects.create(user=cls.other_user, slug="ip4-other", onboarding_completed=True)
        cls.other_gallery = Gallery.objects.create(photographer=cls.other, name="Other", slug="ip4-other")
        cls.foreign_photo = GalleryPhoto.objects.create(
            photographer=cls.other, gallery=cls.other_gallery, original_name="foreign.jpg",
            status=GalleryPhoto.Status.COMPLETED,
        )
        cls.workspace = reverse("photographer_workspace:gallery_workspace", args=[cls.gallery.pk])
        cls.stable = reverse("galleries:stable_gallery_access", args=[cls.gallery.public_id])

    def test_workspace_pages_and_filter_selection(self):
        self.client.force_login(self.owner)
        first = self.client.get(self.workspace, {"tab": "photos", "sort": "name"})
        second = self.client.get(self.workspace, {"tab": "photos", "sort": "name", "page": 2})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(first.context["photos"]), 60)
        self.assertEqual(len(second.context["photos"]), 5)
        self.assertEqual(first.context["photo_page"].paginator.count, 65)
        self.assertContains(first, "page=2")
        first_ids = {photo.pk for photo in first.context["photos"]}
        second_ids = {photo.pk for photo in second.context["photos"]}
        self.assertFalse(first_ids & second_ids)
        result = self.client.get(self.workspace, {"tab": "photos", "selection": "ids", "q": "photo-06"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()["ids"]), {str(photo.pk) for photo in self.photos[60:]})
        self.assertIn("no-store", result["Cache-Control"])

    def test_selection_labels_are_distinct_and_redundant_controls_hidden(self):
        self.client.force_login(self.owner)
        first = self.client.get(self.workspace, {"tab": "photos", "sort": "name"})
        self.assertContains(first, "Select this page (60)")
        self.assertContains(first, "Select all photos (65)")
        self.assertContains(first, "data-select-matching", count=1)
        self.assertNotContains(first, "data-bulk-select-all")
        second = self.client.get(self.workspace, {"tab": "photos", "page": 2})
        self.assertContains(second, "Select this page (5)")
        filtered = self.client.get(self.workspace, {"tab": "photos", "q": "photo-06"})
        self.assertContains(filtered, "Select all matching photos (5)")
        self.assertNotContains(filtered, "data-select-matching")
        self.assertNotContains(filtered, "data-bulk-select-all")
        empty = self.client.get(self.workspace, {"tab": "photos", "q": "not-found"})
        self.assertNotContains(empty, "data-photo-select-all")
        self.assertNotContains(empty, "data-select-matching")
        self.assertContains(first, "Add to Album")
        self.assertContains(first, "Photos stay in the gallery and in any existing albums.")

    def test_add_to_album_preserves_existing_memberships_and_is_idempotent(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:gallery_photo_bulk_action", args=[self.gallery.pk])
        ids = [str(self.photos[0].pk), str(self.photos[-1].pk)]
        payload = {"action": "add_to_album", "photo_ids": ids, "album_id": self.last_album.pk}
        before = set(AlbumPhoto.objects.filter(photo_id__in=ids).values_list("album_id", "photo_id"))
        before_count = GalleryPhoto.objects.filter(gallery=self.gallery).count()
        for _ in range(2):
            response = self.client.post(url, json.dumps(payload), content_type="application/json")
            self.assertEqual(response.status_code, 200)
        after = set(AlbumPhoto.objects.filter(photo_id__in=ids).values_list("album_id", "photo_id"))
        self.assertEqual(after, before | {(self.last_album.pk, self.photos[0].pk)})
        self.assertEqual(AlbumPhoto.objects.filter(album=self.last_album, photo_id__in=ids).count(), 2)
        self.assertEqual(GalleryPhoto.objects.filter(gallery=self.gallery).count(), before_count)

    def test_add_to_album_rejects_foreign_album_and_photo(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:gallery_photo_bulk_action", args=[self.gallery.pk])
        foreign_album = Album.objects.create(gallery=self.other_gallery, name="Foreign")
        before = AlbumPhoto.objects.count()
        payload = {"action": "add_to_album", "photo_ids": [str(self.photos[0].pk)], "album_id": foreign_album.pk}
        self.assertEqual(self.client.post(url, json.dumps(payload), content_type="application/json").status_code, 404)
        payload.update(photo_ids=[str(self.foreign_photo.pk)], album_id=self.last_album.pk)
        self.assertEqual(self.client.post(url, json.dumps(payload), content_type="application/json").status_code, 400)
        payload.update(photo_ids=[str(self.photos[0].pk)], album_id="invalid")
        self.assertEqual(self.client.post(url, json.dumps(payload), content_type="application/json").status_code, 400)
        self.assertEqual(AlbumPhoto.objects.count(), before)

    def test_selection_requires_current_gallery_authorization(self):
        self.client.force_login(self.other_user)
        response = self.client.get(self.workspace, {"tab": "photos", "selection": "ids"})
        self.assertEqual(response.status_code, 404)

    def test_bulk_mutation_across_pages_and_foreign_id_rejection(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:gallery_photo_bulk_action", args=[self.gallery.pk])
        ids = [str(self.photos[0].pk), str(self.photos[-1].pk)]
        result = self.client.post(url, json.dumps({"action": "visibility", "visible": False, "photo_ids": ids}), content_type="application/json")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(GalleryPhoto.objects.filter(pk__in=ids, is_visible=False).count(), 2)
        result = self.client.post(url, json.dumps({"action": "visibility", "visible": False, "photo_ids": [str(self.foreign_photo.pk)]}), content_type="application/json")
        self.assertEqual(result.status_code, 400)
        self.foreign_photo.refresh_from_db()
        self.assertTrue(self.foreign_photo.is_visible)

    def test_album_workspace_is_bounded(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        first = self.client.get(url)
        second = self.client.get(url, {"page": 2})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(first.context["memberships"]), 60)
        self.assertEqual(len(second.context["memberships"]), 5)
        self.assertEqual(first.context["album_total"], 65)

    @override_settings(GALLERY_STORAGE_BACKEND="default")
    def test_album_cover_local_storage_uses_authorized_media_route(self):
        self.client.force_login(self.owner)
        photo = self.photos[0]
        Album.objects.filter(pk=self.album.pk).update(cover_photo=photo)
        expected = reverse("photographer_workspace:gallery_photo_media", args=[photo.pk])
        workspace_url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        edit_url = reverse("photographer_workspace:edit_album", args=[self.album.pk])
        workspace = self.client.get(workspace_url)
        self.assertEqual(workspace.context["album_header_cover"], expected)
        edit = self.client.get(edit_url)
        self.assertEqual(edit.context["current_cover_url"], expected)
        self.assertContains(self.client.get(edit_url + "?drawer=1"), expected)

    @override_settings(GALLERY_STORAGE_BACKEND="b2")
    def test_al2_album_workspace_reuses_photo_layout_and_preserves_actions(self):
        self.client.force_login(self.owner)
        Album.objects.filter(pk=self.album.pk).update(cover_photo=self.photos[0])
        url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "lp-album-workspace--al2")
        self.assertContains(response, "lp-photo-controlbar__filters")
        self.assertContains(response, "data-grid-size")
        self.assertContains(response, "data-album-details")
        self.assertContains(response, "Select this page (60)")
        self.assertContains(response, "data-album-photo-check", count=60)
        self.assertContains(response, "Remove from Album")
        self.assertContains(response, "Move to Album")
        self.assertContains(response, "Set cover")
        self.assertNotContains(response, 'class="lp-album-details"')
        self.assertIn("variant=thumbnail", response.context["album_header_cover"])
        self.assertEqual(response.context["album_photo_sort"], "order")
        self.assertContains(response, 'data-album-drop-url')

    def test_al2_album_photo_search_sort_and_empty_states(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        filtered = self.client.get(url, {"q": "photo-06", "sort": "name"})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.context["album_total"], 65)
        self.assertEqual([m.photo.original_name for m in filtered.context["memberships"]],
                         [f"photo-{i:03}.jpg" for i in range(60, 65)])
        self.assertContains(filtered, "Select all matching photos (5)")
        self.assertContains(filtered, "data-photo-result-count>5 of 65 photos")
        self.assertEqual(filtered.context["album_photo_sort"], "name")
        empty = self.client.get(url, {"q": "missing", "sort": "invalid"})
        self.assertContains(empty, "No matching photos")
        self.assertContains(empty, "data-photo-result-count>0 of 65 photos")
        self.assertNotContains(empty, "data-album-select-all")
        self.assertEqual(empty.context["album_photo_sort"], "order")
        small = self.client.get(reverse("photographer_workspace:album_workspace", args=[self.last_album.pk]))
        self.assertContains(small, "Select all (1)")
        blank = Album.objects.create(gallery=self.gallery, name="Empty collection")
        response = self.client.get(reverse("photographer_workspace:album_workspace", args=[blank.pk]))
        self.assertContains(response, "No photos in this album")

    @override_settings(GALLERY_STORAGE_BACKEND="b2")
    def test_al3_shared_cards_show_same_photo_metrics_and_scoped_actions(self):
        photo = self.photos[-1]
        for kind in (GalleryAnalyticsEvent.EventType.FAVORITE,
                     GalleryAnalyticsEvent.EventType.FAVORITE,
                     GalleryAnalyticsEvent.EventType.DOWNLOAD):
            GalleryAnalyticsEvent.objects.create(gallery=self.gallery,
                photographer=self.studio, related_photo=photo, event_type=kind)
        for body in ("First comment", "Second comment"):
            GalleryPhotoComment.objects.create(gallery=self.gallery,
                photo=photo, author=self.owner, body=body)
        Album.objects.filter(pk=self.last_album.pk).update(cover_photo=photo)
        self.client.force_login(self.owner)
        gallery = self.client.get(self.workspace, {"tab": "photos", "q": photo.original_name})
        album = self.client.get(reverse("photographer_workspace:album_workspace", args=[self.last_album.pk]))
        for response in (gallery, album):
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, "photographer_workspace/galleries/components/photo_card.html")
            self.assertTemplateUsed(response, "photographer_workspace/galleries/components/photo_preview.html")
            self.assertTemplateUsed(response, "photographer_workspace/galleries/components/photo_filter.html")
            self.assertTemplateUsed(response, "photographer_workspace/galleries/components/photo_size.html")
            self.assertContains(response, "data-photo-preview-dialog", count=1)
            self.assertContains(response, f'data-preview-photo-id="{photo.pk}"')
            self.assertContains(response, 'aria-label="2 favorites"')
            self.assertContains(response, 'aria-label="2 comments"')
            self.assertContains(response, 'aria-label="1 downloads"')
            self.assertContains(response, "variant=thumbnail")
            self.assertContains(response, "variant=preview")
            self.assertNotContains(response, "First comment")
        self.assertContains(gallery, 'data-photo-action="delete"')
        self.assertContains(gallery, 'data-photo-action="cover"')
        self.assertContains(gallery, "data-photo-move")
        self.assertNotContains(album, 'data-photo-action="delete"')
        self.assertNotContains(album, 'data-photo-action="cover"')
        self.assertNotContains(album, "data-photo-move")
        self.assertContains(album, "data-album-photo-check", count=1)
        self.assertContains(album, 'class="lp-photo-card__cover"', count=1)
        self.assertNotContains(gallery, 'class="lp-photo-card__cover"')
        self.assertContains(album, "Remove from Album")
        feedback = self.client.get(reverse("photographer_workspace:gallery_photo_comments", args=[photo.pk]))
        self.assertContains(feedback, "First comment")
        self.assertContains(feedback, "Second comment")

    @override_settings(GALLERY_STORAGE_BACKEND="local")
    def test_al3_album_card_preserves_authorized_local_media_fallback(self):
        self.client.force_login(self.owner)
        photo = self.photos[-1]
        url = reverse("photographer_workspace:album_workspace", args=[self.last_album.pk])
        media = reverse("photographer_workspace:gallery_photo_media", args=[photo.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'<img src="{media}"')
        self.assertContains(response, f'data-preview-url="{media}"')
        self.assertContains(response, f'data-preview-photo-id="{photo.pk}"')
        self.assertNotContains(response, "data-gallery-thumbnail=")
        self.assertNotContains(response, "variant=preview")
        self.assertNotContains(response, 'data-photo-action="delete"')

    def test_al3_album_metrics_do_not_add_per_photo_queries(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        with CaptureQueriesContext(connection) as small:
            response = self.client.get(url, {"page": 2})
        self.assertEqual(len(response.context["memberships"]), 5)
        with CaptureQueriesContext(connection) as large:
            response = self.client.get(url)
        self.assertEqual(len(response.context["memberships"]), 60)
        self.assertLessEqual(len(large), len(small) + 1)
        with self.assertNumQueries(0):
            for membership in response.context["memberships"]:
                self.assertEqual(membership.photo.gallery.pk, self.gallery.pk)
                self.assertEqual(membership.photo.client_favorite_count, 0)
                self.assertEqual(membership.photo.client_download_count, 0)
                self.assertEqual(membership.photo.client_comment_count, 0)

    def test_al4_picker_is_bounded_excludes_members_and_filters(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_workspace", args=[self.last_album.pk])
        pending = GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.studio,
            original_name="pending.jpg", status=GalleryPhoto.Status.QUEUED,
            file=f"galleries/{self.studio.pk}/{self.gallery.pk}/originals/pending.jpg")
        first = self.client.get(url, {"picker": "1"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first["Cache-Control"], "private, no-store")
        data = first.json()
        self.assertEqual(data["total"], 64)
        self.assertEqual(len(data["photos"]), 60)
        second = self.client.get(url, {"picker": "1", "page": 2}).json()
        self.assertEqual(len(second["photos"]), 4)
        ids = {row["id"] for row in data["photos"] + second["photos"]}
        self.assertEqual(ids, {str(photo.pk) for photo in self.photos[:-1]})
        self.assertNotIn(str(pending.pk), ids)
        filtered = self.client.get(url, {"picker": "1", "q": "photo-06"}).json()
        self.assertEqual(filtered["total"], 4)
        self.assertEqual(len(filtered["photos"]), 4)

    def test_al4_add_photos_preserves_other_memberships_and_files(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_photo_action", args=[self.last_album.pk])
        ids = [self.photos[0].pk, self.photos[1].pk, self.photos[-1].pk]
        original_files = list(GalleryPhoto.objects.filter(gallery=self.gallery).order_by("pk").values_list("file", flat=True))
        for _ in range(2):
            result = self.client.post(url, {"action": "add", "photo_ids": ids})
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.json()["ok"])
        self.assertEqual(self.last_album.photos.count(), 3)
        self.assertEqual(self.album.photos.count(), 65)
        self.assertEqual(self.hidden_album.photos.count(), 1)
        self.assertEqual(original_files, list(GalleryPhoto.objects.filter(gallery=self.gallery).order_by("pk").values_list("file", flat=True)))
        picker = self.client.get(reverse("photographer_workspace:album_workspace", args=[self.last_album.pk]), {"picker":"1"}).json()
        self.assertEqual(picker["total"], 62)

    def test_al4_add_rejects_invalid_selection_atomically_and_foreign_album(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_photo_action", args=[self.last_album.pk])
        foreign = Album.objects.create(gallery=self.other_gallery, name="Foreign")
        for ids in ([self.photos[0].pk, self.foreign_photo.pk], ["invalid"], [], ["1"] * 901):
            with self.subTest(ids=ids[:2]):
                self.assertEqual(self.client.post(url, {"action":"add", "photo_ids":ids}).status_code, 400)
        self.assertEqual(self.last_album.photos.count(), 1)
        foreign_url = reverse("photographer_workspace:album_workspace", args=[foreign.pk])
        self.assertEqual(self.client.get(foreign_url, {"picker":"1"}).status_code, 404)
        foreign_action = reverse("photographer_workspace:album_photo_action", args=[foreign.pk])
        self.assertEqual(self.client.post(foreign_action, {"action":"add","photo_ids":[self.photos[0].pk]}).status_code, 404)

    def test_al4_read_only_assigned_member_cannot_open_or_submit_new_workflows(self):
        from apps.dashboard.models import StudioMembership, StudioRole, StudioRolePermission
        worker = make_user("al4-read-only@example.com")
        role = StudioRole.objects.create(studio=self.studio, code="al4-viewer",
                                        name="Gallery Viewer", explicit_authorization=True)
        StudioRolePermission.objects.bulk_create([
            StudioRolePermission(role=role, permission=permission, scope="assigned")
            for permission in ("galleries", "galleries.view")
        ])
        member = StudioMembership.objects.create(studio=self.studio, user=worker,
            role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE,
            access_role=role)
        self.gallery.assigned_members.add(member)
        self.client.force_login(worker)
        url = reverse("photographer_workspace:album_workspace", args=[self.last_album.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "data-al4-open-picker")
        self.assertNotContains(response, "data-al4-open-details")
        self.assertNotContains(response, "data-album-photo-check")
        self.assertNotContains(response, "data-album-single")
        self.assertNotContains(response, "data-album-bulk")
        self.assertEqual(self.client.get(url, {"selection": "ids"}).status_code, 403)
        self.assertEqual(self.client.get(url, {"picker":"1"}).status_code, 403)
        edit = reverse("photographer_workspace:edit_album", args=[self.last_album.pk]) + "?drawer=1"
        self.assertEqual(self.client.get(edit).status_code, 403)
        self.assertEqual(self.client.post(edit, {"name":"Forbidden"}).status_code, 403)
        action = reverse("photographer_workspace:album_photo_action", args=[self.last_album.pk])
        self.assertEqual(self.client.post(action, {"action":"add","photo_ids":[self.photos[0].pk]}).status_code, 403)
        for operation in ("cover", "remove", "move"):
            self.assertEqual(self.client.post(action, {"action": operation, "photo_ids": [self.photos[-1].pk],
                                                       "target_album": self.hidden_album.pk}).status_code, 403)
        self.assertEqual(self.last_album.photos.count(), 1)

    def test_compact_photo_toolbar_reports_contextual_counts(self):
        self.client.force_login(self.owner)
        album_url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        for url, params in ((album_url, {}), (self.workspace, {"tab": "photos"})):
            for query, expected in (("", "65 photos"), ("photo-06", "5 of 65 photos"), ("not-found", "0 of 65 photos")):
                response = self.client.get(url, {**params, "q": query})
                self.assertContains(response, 'data-photo-result-count>' + expected)
                if url == album_url:
                    self.assertContains(response, 'class="lp-photo-section-sr"')
                else:
                    self.assertContains(response, 'aria-labelledby="gallery-photos-heading"')
                    self.assertContains(response, '<h2 id="gallery-photos-heading">Photos</h2>', count=1)
                self.assertNotContains(response, "Photo library</span><h2>")
    
    def test_al5_matching_selection_is_album_scoped(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        response = self.client.get(url)
        self.assertContains(response, "Select all photos (65)")
        result = self.client.get(url, {"selection": "ids", "q": "photo-06"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()["ids"]), {str(photo.pk) for photo in self.photos[60:]})
        self.assertIn("no-store", result["Cache-Control"])
        small = reverse("photographer_workspace:album_workspace", args=[self.last_album.pk])
        self.assertEqual(self.client.get(small, {"selection": "ids"}).json()["ids"], [str(self.photos[-1].pk)])

    def test_al5_rejects_nonmembers_and_invalid_moves_without_mutation(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_photo_action", args=[self.last_album.pk])
        before = set(AlbumPhoto.objects.values_list("album_id", "photo_id"))
        for action in ("remove", "cover", "move"):
            result = self.client.post(url, {"action": action, "photo_ids": [self.photos[0].pk],
                                          "target_album": self.hidden_album.pk})
            self.assertEqual(result.status_code, 403)
        for target in (self.last_album.pk, "invalid"):
            self.assertEqual(self.client.post(url, {"action": "move", "photo_ids": [self.photos[-1].pk],
                                                   "target_album": target}).status_code, 400)
        self.assertEqual(self.client.post(url, {"action": "remove", "photo_ids": ["invalid"]}).status_code, 400)
        self.assertEqual(self.client.post(url, {"action": "remove", "photo_ids": [self.photos[-1].pk] * 901}).status_code, 400)
        self.assertEqual(set(AlbumPhoto.objects.values_list("album_id", "photo_id")), before)

    def test_al5_move_and_remove_preserve_files_and_other_memberships(self):
        self.client.force_login(self.owner)
        photo = self.photos[-1]
        Album.objects.filter(pk=self.last_album.pk).update(cover_photo=photo)
        url = reverse("photographer_workspace:album_photo_action", args=[self.last_album.pk])
        response = self.client.post(url, {"action": "move", "photo_ids": [photo.pk],
                                         "target_album": self.hidden_album.pk}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 200)
        self.last_album.refresh_from_db()
        self.assertIsNone(self.last_album.cover_photo_id)
        self.assertFalse(self.last_album.photos.exists())
        self.assertEqual(self.hidden_album.photos.filter(pk=photo.pk).count(), 1)
        self.assertTrue(self.album.photos.filter(pk=photo.pk).exists())
        self.assertTrue(GalleryPhoto.objects.filter(pk=photo.pk, file=photo.file.name).exists())
        url = reverse("photographer_workspace:album_photo_action", args=[self.hidden_album.pk])
        self.assertEqual(self.client.post(url, {"action": "cover", "photo_ids": [photo.pk]},
                                         HTTP_X_REQUESTED_WITH="XMLHttpRequest").status_code, 200)
        self.assertEqual(self.client.post(url, {"action": "remove", "photo_ids": [photo.pk]},
                                         HTTP_X_REQUESTED_WITH="XMLHttpRequest").status_code, 200)
        self.hidden_album.refresh_from_db()
        self.assertIsNone(self.hidden_album.cover_photo_id)
        self.assertTrue(self.album.photos.filter(pk=photo.pk).exists())

    def test_album_form_redesign_shares_fields_and_preserves_cover(self):
        self.client.force_login(self.owner)
        photo = self.photos[-1]
        Album.objects.filter(pk=self.last_album.pk).update(cover_photo=photo)
        create_url = reverse("photographer_workspace:create_album", args=[self.gallery.pk])
        edit_url = reverse("photographer_workspace:edit_album", args=[self.last_album.pk])
        for url in (create_url, edit_url, edit_url + "?drawer=1"):
            response = self.client.get(url)
            self.assertContains(response, "data-album-cover-editor")
            self.assertContains(response, 'name="cover_image"', count=1)
            self.assertContains(response, 'name="display_order"', count=1)
            self.assertContains(response, 'class="required-mark"')
            if url == create_url:
                self.assertNotContains(response, "data-cover-original")
            else:
                self.assertContains(response, "data-cover-original")
        payload = {"name": "Updated album", "description": "", "visibility": "public", "display_order": 2}
        self.assertEqual(self.client.post(edit_url, payload).status_code, 302)
        self.last_album.refresh_from_db()
        self.assertEqual(self.last_album.cover_photo_id, photo.pk)
        self.assertEqual(self.last_album.display_order, 2)

    def test_al4_drawer_uses_existing_form_and_validates_in_place(self):
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:edit_album", args=[self.last_album.pk]) + "?drawer=1"
        workspace = self.client.get(reverse("photographer_workspace:album_workspace", args=[self.last_album.pk]))
        self.assertContains(workspace, "data-al4-open-picker")
        self.assertContains(workspace, "data-al4-open-details")
        self.assertNotContains(workspace, "data-al4-details-form")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-al4-details-form")
        self.assertContains(response, "Last album")
        cache_directives = {
            directive.strip().lower()
            for directive in response["Cache-Control"].split(",")
        }
        self.assertIn("private", cache_directives)
        self.assertIn("no-store", cache_directives)
        self.assertNotIn("public", cache_directives)
        payload = {"name":"", "description":"Updated collection", "visibility":"hidden", "display_order":4}
        invalid = self.client.post(url, payload)
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("name", invalid.json()["errors"])
        payload["name"] = self.album.name
        duplicate = self.client.post(url, payload)
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("name", duplicate.json()["errors"])
        payload["name"] = "Renamed collection"
        saved = self.client.post(url, payload)
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()["ok"])
        self.last_album.refresh_from_db()
        self.assertEqual(self.last_album.name, "Renamed collection")
        self.assertEqual(self.last_album.description, "Updated collection")
        self.assertEqual(self.last_album.visibility, Album.Visibility.HIDDEN)
        self.assertEqual(self.last_album.display_order, 4)
        self.assertEqual(self.last_album.photos.count(), 1)

    def test_studio_scoped_preview_uses_delivery_toolbar_without_preview_tags(self):
        from apps.dashboard.studio_urls import studio_url

        self.client.force_login(self.owner)
        url = studio_url(self.studio, "photographer_workspace:gallery_preview", args=[self.gallery.pk])
        for design in Gallery.DesignTemplate.values:
            with self.subTest(design=design):
                Gallery.objects.filter(pk=self.gallery.pk).update(design_template=design)
                response = self.client.get(url, {"page": 2})
                self.assertEqual(response.status_code, 200)
                toolbar = response.context["photo_page"].engagement
                self.assertTrue(toolbar["totals"])
                self.assertTrue(toolbar["activities"])
                self.assertTrue(all(count == 0 for _, _, count in toolbar["activities"]))
                self.assertContains(response, 'data-le-panel="engagement"', count=1)
                self.assertContains(response, 'data-le-panel="activities"', count=1)
                self.assertNotContains(response, "Engagement data unavailable")
                self.assertNotContains(response, "data-view-url=")
                self.assertNotContains(response, "data-photo-export=")

    def test_all_four_delivered_designs_and_preview_have_real_page_links(self):
        for design in Gallery.DesignTemplate.values:
            with self.subTest(design=design):
                Gallery.objects.filter(pk=self.gallery.pk).update(design_template=design)
                self.client.logout()
                first = self.client.get(self.stable)
                second = self.client.get(self.stable, {"page": 2})
                self.assertEqual(first.status_code, 200)
                self.assertEqual(second.status_code, 200)
                self.assertEqual(len(first.context["photos"]), 60)
                self.assertEqual(len(second.context["photos"]), 5)
                self.assertContains(first, "page=2")
                self.assertContains(second, "page=1")
                self.client.force_login(self.owner)
                preview = self.client.get(reverse("photographer_workspace:gallery_preview", args=[self.gallery.pk]), {"page": 2})
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(len(preview.context["photos"]), 5)

    def test_album_badges_count_ready_photos_across_pages_and_filters(self):
        GalleryPhoto.objects.filter(pk=self.photos[0].pk).update(is_visible=False)
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:gallery_preview", args=[self.gallery.pk])
        for design in Gallery.DesignTemplate.values:
            with self.subTest(design=design):
                Gallery.objects.filter(pk=self.gallery.pk).update(design_template=design)
                for response in (self.client.get(self.stable, {"page": 2}),
                                 self.client.get(url, {"album": self.last_album.pk})):
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(
                        {album.pk: album.client_photo_count for album in response.context["albums"]},
                        {self.album.pk: 64, self.last_album.pk: 1},
                    )
                    self.assertContains(response, 'aria-label="64 photos"')
                    self.assertContains(response, 'aria-label="1 photo"')

    def test_album_filter_spans_all_photos_but_excludes_hidden_album_and_photo(self):
        response = self.client.get(self.stable, {"album": self.last_album.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([p.pk for p in response.context["photos"]], [self.photos[-1].pk])
        response = self.client.get(self.stable, {"album": self.hidden_album.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["photos"], [])
        GalleryPhoto.objects.filter(pk=self.photos[-1].pk).update(is_visible=False)
        response = self.client.get(self.stable, {"album": self.last_album.pk})
        self.assertEqual(response.context["photos"], [])

    def test_invited_favorite_filter_does_not_expose_other_recipient_or_change_download_limit(self):
        GalleryPermission.objects.create(gallery=self.gallery, favorite_photos=True, download_images=True)
        invite = GalleryInvitation.objects.create(gallery=self.gallery, client_name="Guest", email="ip4-guest@example.com", status=GalleryInvitation.Status.ACTIVE)
        token, raw = AccessToken.issue(invite)
        guest = make_user(invite.email)
        GalleryAnalyticsEvent.objects.create(gallery=self.gallery, photographer=self.studio,
            authenticated_user=guest, visitor_identifier=token.token_hash, related_photo=self.photos[-1], event_type=GalleryAnalyticsEvent.EventType.FAVORITE)
        GalleryAnalyticsEvent.objects.create(gallery=self.gallery, photographer=self.studio,
            authenticated_user=self.other_user, visitor_identifier="another-recipient", related_photo=self.photos[0], event_type=GalleryAnalyticsEvent.EventType.FAVORITE)
        GallerySettings.objects.create(gallery=self.gallery, gallery_url=self.gallery.slug, download_limit=1)
        url = reverse("galleries:client_gallery_access", args=[raw])
        anonymous = self.client.get(url, {"favorites": "1"})
        self.assertFalse(anonymous.context["photo_page"].engagement["activities"])
        self.assertFalse(anonymous.context["photo_page"].engagement["active"])
        self.client.force_login(guest)
        response = self.client.get(url, {"favorites": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([p.pk for p in response.context["photos"]], [self.photos[-1].pk])
        self.assertTrue(response.context["can_download"])
        self.assertFalse(response.context["can_download_gallery"])

    def test_preview_refresh_never_issues_original_and_omits_hidden_foreign_photos(self):
        GalleryPhoto.objects.filter(pk=self.photos[1].pk).update(is_visible=False)
        response = self.client.get(self.stable, {"thumbnail_refresh": "1", "variant": "preview",
            "id": [self.photos[0].pk, self.photos[1].pk, self.foreign_photo.pk]})
        self.assertEqual(response.status_code, 200)
        urls = response.json()["photos"]
        self.assertEqual(set(urls), {str(self.photos[0].pk)})
        self.assertEqual(parse_qs(urlsplit(urls[str(self.photos[0].pk)]).query)["variant"], ["preview"])
        self.assertIn("no-store", response["Cache-Control"])

    @override_settings(GALLERY_STORAGE_BACKEND="b2")
    def test_directory_uses_signed_card_derivative_without_original_proxy_fallback(self):
        from django.utils.html import escape
        from apps.galleries.media_delivery import sign_media_path

        self.client.force_login(self.owner)
        response = self.client.get(reverse("photographer_workspace:all_galleries"))
        self.assertEqual(response.status_code, 200)
        card = response.context["gallery_page"].object_list[0]
        self.assertEqual(card.pk, self.gallery.pk)
        parsed = urlsplit(card.card_thumbnail_url)
        query = parse_qs(parsed.query)
        self.assertEqual(query["variant"], ["card"])
        self.assertEqual(query["signature"], [
            sign_media_path(parsed.path, int(query["expires"][0]), "card")
        ])
        self.assertTrue(parsed.path.endswith("/" + self.photos[-1].file.name))
        self.assertContains(response, escape(card.card_thumbnail_url))
        self.assertNotContains(response, "data-gallery-fallback-url")
        self.assertNotContains(response, reverse("photographer_workspace:gallery_photo_media", args=[self.photos[-1].pk]))

    def test_al6_album_scaling_and_selection_cap(self):
        """Exercise actual album memberships at 100, 1,000 and 10,000 rows."""
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        baseline_queries = None
        previous = 65
        for total in (100, 1000, 10000):
            photos = GalleryPhoto.objects.bulk_create([
                GalleryPhoto(gallery=self.gallery, photographer=self.studio,
                    file=f"galleries/{self.studio.pk}/{self.gallery.pk}/originals/al6-{i:05}.jpg",
                    original_name=f"al6-{i:05}.jpg", status=GalleryPhoto.Status.COMPLETED)
                for i in range(previous, total)
            ], batch_size=500)
            AlbumPhoto.objects.bulk_create([
                AlbumPhoto(album=self.album, photo=photo, position=i)
                for i, photo in enumerate(photos, previous)
            ], batch_size=500)
            previous = total
            with CaptureQueriesContext(connection) as captured:
                response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context["album_total"], total)
            self.assertEqual(len(response.context["memberships"]), 60)
            if baseline_queries is None:
                baseline_queries = len(captured)
            self.assertLessEqual(len(captured), baseline_queries + 2)
            last = self.client.get(url, {"page": (total + 59) // 60})
            self.assertEqual(len(last.context["memberships"]), total % 60 or 60)
            selection = self.client.get(url, {"selection": "ids"})
            self.assertIn("no-store", selection["Cache-Control"])
            if total <= 900:
                self.assertEqual(len(set(selection.json()["ids"])), total)
            else:
                self.assertEqual(selection.status_code, 400)
                self.assertContains(response, "Narrow your search to select all matching photos.")
        filtered = self.client.get(url, {"q": "al6-0999", "selection": "ids"})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(len(filtered.json()["ids"]), 10)
        picker = self.client.get(reverse("photographer_workspace:album_workspace",
            args=[self.last_album.pk]), {"picker": "1"})
        self.assertEqual(picker.status_code, 200)
        self.assertEqual(len(picker.json()["photos"]), 60)
        self.assertEqual(picker.json()["total"], 9999)

    def test_al6_foreign_album_endpoints_are_not_accessible(self):
        self.client.force_login(self.other_user)
        workspace = reverse("photographer_workspace:album_workspace", args=[self.album.pk])
        edit = reverse("photographer_workspace:edit_album", args=[self.album.pk])
        action = reverse("photographer_workspace:album_photo_action", args=[self.album.pk])
        for url in (workspace, workspace + "?picker=1", workspace + "?selection=ids", edit, edit + "?drawer=1"):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(action, {"action": "remove", "photo_ids": [self.photos[0].pk]}).status_code, 404)
        self.assertTrue(AlbumPhoto.objects.filter(album=self.album, photo=self.photos[0]).exists())

    def test_ten_thousand_photo_metadata_fixture_remains_bounded(self):
        """No storage I/O: validates ORM/render scaling, not actual media transfer."""
        self.client.force_login(self.owner)
        params = {"tab": "photos", "sort": "name"}
        with CaptureQueriesContext(connection) as small:
            first = self.client.get(self.workspace, params)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(first.context["photos"]), 60)
        GalleryPhoto.objects.bulk_create([
            GalleryPhoto(gallery=self.gallery, photographer=self.studio,
                file=f"galleries/{self.studio.pk}/{self.gallery.pk}/originals/large-{i:05}.jpg",
                original_name=f"large-{i:05}.jpg", status=GalleryPhoto.Status.COMPLETED)
            for i in range(9935)
        ], batch_size=500)
        with CaptureQueriesContext(connection) as large:
            first_large = self.client.get(self.workspace, params)
        self.assertEqual(first_large.status_code, 200)
        self.assertEqual(first_large.context["photo_page"].paginator.count, 10000)
        self.assertEqual(len(first_large.context["photos"]), 60)
        self.assertLessEqual(len(large), len(small) + 2)
        # A far page and a complete selection must remain reachable.
        last = self.client.get(self.workspace, {**params, "page": 167})
        self.assertEqual(last.status_code, 200)
        self.assertEqual(len(last.context["photos"]), 40)
        selection = self.client.get(self.workspace, {"tab": "photos", "selection": "ids"})
        self.assertEqual(selection.status_code, 200)
        self.assertEqual(len(set(selection.json()["ids"])), 10000)
        GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.studio,
            original_name="over-limit.jpg", status=GalleryPhoto.Status.COMPLETED)
        self.assertEqual(self.client.get(self.workspace, {"tab": "photos", "selection": "ids"}).status_code, 400)
        self.client.logout()
        for design in Gallery.DesignTemplate.values:
            with self.subTest(design=design):
                Gallery.objects.filter(pk=self.gallery.pk).update(design_template=design)
                delivered = self.client.get(self.stable, {"page": 167})
                self.assertEqual(delivered.status_code, 200)
                self.assertEqual(delivered.context["photo_page"].paginator.count, 10001)
                self.assertEqual(len(delivered.context["photos"]), 41)

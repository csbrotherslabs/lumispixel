from django.test import TestCase, override_settings
from unittest.mock import patch
from io import BytesIO
from urllib.parse import parse_qs, urlparse
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.dashboard.models import StudioMembership
from apps.dashboard.test_dashboard import make_user
from apps.clients.models import Client
from apps.galleries.models import Gallery, GalleryInvitation, GalleryPhoto


class PremiumGalleryCardsTests(TestCase):
    def setUp(self):
        self.owner = make_user("premium-owner@example.com")
        self.owner.first_name = "Studio"
        self.owner.last_name = "Owner"
        self.owner.save(update_fields=["first_name", "last_name"])
        self.studio = PhotographerProfile.objects.create(
            user=self.owner, slug="premium-studio", onboarding_completed=True,
            business_type=PhotographerProfile.BusinessType.STUDIO,
        )
        self.gallery = Gallery.objects.create(
            photographer=self.studio, name="Reception", slug="reception",
            status=Gallery.Status.PUBLISHED, published_at=timezone.now(),
        )
        self.unassigned = Gallery.objects.create(
            photographer=self.studio, name="Unassigned gallery", slug="unassigned",
        )
        self.members = []
        for index, name in enumerate(("Alex", "Jordan")):
            user = make_user(f"premium-member-{index}@example.com")
            user.first_name = name
            user.last_name = "Photographer"
            user.save(update_fields=["first_name", "last_name"])
            member = StudioMembership.objects.create(
                studio=self.studio, user=user, status=StudioMembership.Status.ACTIVE,
            )
            self.members.append(member)
        self.gallery.assigned_members.add(*self.members)
        self.client.force_login(self.owner)
        self.url = reverse("photographer_workspace:all_galleries")
        self.action_url = reverse("photographer_workspace:gallery_actions")

    def _card_photo(self):
        return GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.studio, original_name="card.jpg",
            file=f"galleries/{self.studio.pk}/{self.gallery.pk}/originals/card.jpg",
            status=GalleryPhoto.Status.COMPLETED, is_cover=True,
        )

    @override_settings(GALLERY_STORAGE_BACKEND="b2", MEDIA_DELIVERY_BASE_URL="https://media.example.test",
                       MEDIA_SIGNING_SECRET="test-card-signing-secret-not-for-production",
                       GALLERY_STORAGE_ENVIRONMENT="dev", MEDIA_SIGNED_URL_TTL=900)
    def test_cards_use_signed_derivatives_never_originals(self):
        photo = self._card_photo()
        response = self.client.get(self.url)
        card = next(g for g in response.context["gallery_page"] if g.pk == self.gallery.pk)
        self.assertEqual(parse_qs(urlparse(card.card_thumbnail_url).query)["variant"], ["card"])
        self.assertIn("/originals/card.jpg", urlparse(card.card_thumbnail_url).path)
        self.assertNotContains(response, "data-gallery-fallback-url")
        self.assertNotContains(response, reverse("photographer_workspace:gallery_photo_media", args=[photo.pk]))
        Gallery.objects.filter(pk=self.gallery.pk).update(cover_image="galleries/covers/2026/12/custom.jpg")
        response = self.client.get(self.url)
        card = next(g for g in response.context["gallery_page"] if g.pk == self.gallery.pk)
        parsed = urlparse(card.card_thumbnail_url)
        self.assertIn(f"/galleries/covers-v2/{self.gallery.pk}/originals/", parsed.path)
        self.assertEqual(parse_qs(parsed.query)["variant"], ["thumbnail"])
        self.assertNotContains(response, "galleries/covers/2026/12/custom.jpg")
        self.assertNotContains(response, "data-gallery-fallback-url")

    @override_settings(GALLERY_STORAGE_BACKEND="b2", MEDIA_DELIVERY_BASE_URL="https://media.example.test",
                       MEDIA_SIGNING_SECRET="test-card-signing-secret-not-for-production",
                       GALLERY_STORAGE_ENVIRONMENT="dev", MEDIA_SIGNED_URL_TTL=900)
    def test_edit_previews_use_current_cover_without_uploading_or_signing_original(self):
        from django.utils.html import escape

        url = reverse("photographer_workspace:edit_gallery", args=[self.gallery.pk])
        photo = self._card_photo()
        # A later eligible image must not override an explicitly selected cover.
        GalleryPhoto.objects.create(
            gallery=self.gallery, photographer=self.studio, original_name="other.jpg",
            file=f"galleries/{self.studio.pk}/{self.gallery.pk}/originals/other.jpg",
            status=GalleryPhoto.Status.COMPLETED,
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        cover = response.context["current_cover_url"]
        self.assertEqual(parse_qs(urlparse(cover).query)["variant"], ["card"])
        self.assertIn("/originals/card.jpg", urlparse(cover).path)
        self.assertContains(response, f'src="{escape(cover)}"', count=2)
        self.assertNotContains(response, "Your cover will appear here")
        self.assertNotContains(response, reverse("photographer_workspace:gallery_photo_media", args=[photo.pk]))
        self.gallery.refresh_from_db()
        self.assertFalse(self.gallery.cover_image)
        self.assertTrue(GalleryPhoto.objects.get(pk=photo.pk).is_cover)

        Gallery.objects.filter(pk=self.gallery.pk).update(cover_image="galleries/covers/2026/12/custom.jpg")
        response = self.client.get(url)
        cover = response.context["current_cover_url"]
        self.assertEqual(parse_qs(urlparse(cover).query)["variant"], ["thumbnail"])
        self.assertIn(f"/galleries/covers-v2/{self.gallery.pk}/originals/", urlparse(cover).path)
        self.assertContains(response, f'src="{escape(cover)}"', count=2)
        self.assertNotContains(response, "galleries/covers/2026/12/custom.jpg")

    @override_settings(GALLERY_STORAGE_BACKEND="local")
    def test_edit_cover_fallback_and_empty_gallery(self):
        from django.utils.html import escape

        url = reverse("photographer_workspace:edit_gallery", args=[self.gallery.pk])
        response = self.client.get(url)
        self.assertEqual(response.context["current_cover_url"], "")
        self.assertContains(response, "Your cover will appear here")
        photo = self._card_photo()
        # Without an explicit cover, the card and editor pick an eligible photo.
        GalleryPhoto.objects.filter(pk=photo.pk).update(is_cover=False)
        response = self.client.get(url)
        cover = reverse("photographer_workspace:gallery_card_thumbnail", args=[self.gallery.pk])
        self.assertEqual(response.context["current_cover_url"], cover)
        self.assertContains(response, f'src="{escape(cover)}"', count=2)
        GalleryPhoto.objects.filter(pk=photo.pk).update(is_visible=False)
        response = self.client.get(url)
        self.assertEqual(response.context["current_cover_url"], "")
        self.assertContains(response, "Your cover will appear here")

    @override_settings(GALLERY_STORAGE_BACKEND="local")
    def test_local_card_route_only_opens_prebuilt_webp(self):
        from apps.galleries.derivatives import derivative_name
        photo = self._card_photo()
        route = reverse("photographer_workspace:gallery_card_thumbnail", args=[self.gallery.pk])
        with patch("apps.galleries.storage.gallery_photo_storage") as storage:
            stream = BytesIO(b"synthetic-webp")
            storage.return_value.open.return_value = stream
            response = self.client.get(route)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/webp")
            self.assertEqual(b"".join(response.streaming_content), b"synthetic-webp")
            # The Django test client's streaming iterator closes the response
            # on exhaustion with close_old_connections temporarily disconnected.
            # Closing it a second time emits request_finished again and can
            # close the database connection inside TestCase's atomic block.
            self.assertTrue(response.closed)
            self.assertTrue(stream.closed)
            storage.return_value.open.assert_called_once_with(derivative_name(photo.file.name, "card"), "rb")
            storage.return_value.open.side_effect = FileNotFoundError
            self.assertEqual(self.client.get(route).status_code, 404)
            storage.return_value.open.reset_mock()
            self.assertEqual(self.client.get(reverse("photographer_workspace:gallery_card_thumbnail", args=[self.unassigned.pk])).status_code, 404)
            storage.return_value.open.assert_not_called()

    def test_assignments_and_unassigned_filter(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        cards = {item.pk: item for item in response.context["gallery_page"]}
        self.assertEqual(cards[self.gallery.pk].card_photographer, "Alex Photographer, Jordan Photographer")
        self.assertEqual(cards[self.unassigned.pk].card_photographer, "Unassigned")
        self.assertContains(response, "Preview client gallery")
        self.assertContains(response, reverse("galleries:stable_gallery_access", args=[self.gallery.public_id]))
        self.assertContains(response, "Assign photographer")
        response = self.client.get(self.url, {"photographer": self.members[0].pk})
        self.assertEqual([item.pk for item in response.context["gallery_page"]], [self.gallery.pk])
        response = self.client.get(self.url, {"photographer": "unassigned"})
        self.assertEqual([item.pk for item in response.context["gallery_page"]], [self.unassigned.pk])
        response = self.client.get(self.url, {"photographer": 999999999})
        self.assertEqual(list(response.context["gallery_page"]), [])

    def test_client_preview_deduplicates_and_bounds_visible_people(self):
        primary = Client.objects.create(
            photographer=self.studio, first_name="Primary", last_name="Client",
            email="primary@example.com", profile_photo="clients/profile_photos/primary.jpg",
        )
        Gallery.objects.filter(pk=self.gallery.pk).update(client=primary)
        for name, email, status in (
            ("Duplicate primary", "PRIMARY@example.com", GalleryInvitation.Status.ACTIVE),
            ("Saved Client", "saved@example.com", GalleryInvitation.Status.NOT_SENT),
            ("Duplicate saved", "SAVED@example.com", GalleryInvitation.Status.PENDING),
            ("Sent Client", "sent@example.com", GalleryInvitation.Status.PENDING),
            ("Accepted Client", "accepted@example.com", GalleryInvitation.Status.ACTIVE),
            ("Disabled Client", "disabled@example.com", GalleryInvitation.Status.DISABLED),
        ):
            GalleryInvitation.objects.create(gallery=self.gallery, client_name=name, email=email, status=status)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        cards = {item.pk: item for item in response.context["gallery_page"]}
        card = cards[self.gallery.pk]
        self.assertEqual([person["name"] for person in card.card_client_preview],
                         ["Primary Client", "Saved Client", "Sent Client"])
        self.assertEqual(card.card_client_count, 4)
        self.assertEqual(card.card_client_overflow, 1)
        self.assertTrue(card.card_client_preview[0]["photo_url"])
        self.assertEqual(cards[self.unassigned.pk].card_client_count, 0)
        self.assertContains(response, 'aria-label="View 1 more client"')
        self.assertContains(response, 'data-gallery-client-avatar')
        self.assertContains(response, "Not assigned")
        self.assertNotContains(response, "Disabled Client")
        self.assertNotContains(response, "Duplicate saved")

    def test_client_preview_never_looks_up_foreign_crm_photos(self):
        other_user = make_user("avatar-other@example.com")
        other = PhotographerProfile.objects.create(
            user=other_user, slug="avatar-other", onboarding_completed=True,
        )
        Client.objects.create(photographer=other, first_name="Other",
                              email="guest@example.com", profile_photo="clients/foreign.jpg")
        GalleryInvitation.objects.create(gallery=self.gallery, client_name="Guest Client",
                                         email="guest@example.com")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        card = next(item for item in response.context["gallery_page"] if item.pk == self.gallery.pk)
        self.assertEqual(card.card_client_preview[0]["initials"], "GC")
        self.assertEqual(card.card_client_preview[0]["photo_url"], "")
        self.assertNotContains(response, "clients/foreign.jpg")

    def test_confirmation_is_accessibly_labelled_and_uses_real_card_metadata(self):
        Gallery.objects.filter(pk=self.gallery.pk).update(image_count=148)
        response = self.client.get(self.url)
        self.assertContains(response, 'data-gallery-modal')
        self.assertContains(response, 'aria-labelledby="gallery-confirm-title"')
        self.assertContains(response, 'data-gallery-photos="148"')
        self.assertContains(response, 'data-gallery-title="Reception"')
        self.assertContains(response, 'aria-label="Close confirmation"')
        self.assertContains(response, 'data-modal-selection-meta')
        self.assertContains(response, 'This action cannot be undone.')

    def test_individual_owner_fallback(self):
        self.studio.business_type = PhotographerProfile.BusinessType.INDIVIDUAL
        self.studio.save(update_fields=["business_type"])
        response = self.client.get(self.url)
        cards = {item.pk: item for item in response.context["gallery_page"]}
        self.assertEqual(cards[self.unassigned.pk].card_photographer, "Studio Owner")

    def test_duplicate_creates_private_empty_draft(self):
        Gallery.objects.filter(pk=self.gallery.pk).update(
            image_count=1, storage_used=100, cover_image="galleries/covers/example.jpg",
        )
        response = self.client.post(self.action_url, {"action": "duplicate", "gallery_ids": [self.gallery.pk]})
        self.assertEqual(response.status_code, 302)
        duplicate = Gallery.objects.get(photographer=self.studio, name="Reception Copy")
        self.assertNotEqual(duplicate.public_id, self.gallery.public_id)
        self.assertEqual(duplicate.status, Gallery.Status.DRAFT)
        self.assertEqual(duplicate.visibility, Gallery.Visibility.PRIVATE)
        self.assertEqual(duplicate.image_count, 0)
        self.assertEqual(duplicate.storage_used, 0)
        self.assertFalse(duplicate.cover_image)
        self.assertIsNone(duplicate.published_at)
        self.assertFalse(duplicate.photos.exists())

    def test_unpublish_and_foreign_gallery_denied(self):
        foreign_user = make_user("premium-foreign@example.com")
        foreign_studio = PhotographerProfile.objects.create(
            user=foreign_user, slug="premium-foreign", onboarding_completed=True,
        )
        foreign = Gallery.objects.create(
            photographer=foreign_studio, name="Foreign", slug="foreign",
            status=Gallery.Status.PUBLISHED, published_at=timezone.now(),
        )
        response = self.client.post(self.action_url, {"action": "unpublish", "gallery_ids": [foreign.pk]})
        self.assertEqual(response.status_code, 403)
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, Gallery.Status.PUBLISHED)
        response = self.client.post(self.action_url, {"action": "unpublish", "gallery_ids": [self.gallery.pk]})
        self.assertEqual(response.status_code, 302)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.status, Gallery.Status.DRAFT)
        self.assertIsNone(self.gallery.published_at)

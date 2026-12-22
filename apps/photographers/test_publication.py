"""Real request coverage of published snapshots and owner boundaries."""
from tempfile import TemporaryDirectory
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from PIL import Image

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, TransactionTestCase, Client, override_settings, skipUnlessDBFeature
from django.db import DatabaseError, connections, transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.models import PhotographerProfile, PhotographerWebsiteProfile, PhotographerWebsiteSection
from apps.billing.models import Plan
from apps.galleries.models import Gallery, GalleryPermission
from .forms import section_required_fields, PhotographerWebsiteThemeForm
from .publishing import PUBLISHED_KEY
from .tests import make_user


def jpeg_bytes(color):
    stream = BytesIO()
    Image.new('RGB', (8, 8), color=color).save(stream, format='JPEG')
    return stream.getvalue()


class PublicationFixture:
    def setUp(self):
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media))
        Plan.objects.get_or_create(code='free', defaults={'name': 'Free', 'is_active': True})
        self.owner = make_user(email="publication-owner@example.test", primary_role="photographer")
        self.profile = PhotographerProfile.objects.create(user=self.owner, slug="publication-test",
            business_name="Publication Studio", onboarding_completed=True)
        self.website, _ = PhotographerWebsiteProfile.objects.get_or_create(photographer_profile=self.profile)
        self.website.sections.all().delete()
        for index, key in enumerate(("hero", "contact", "reviews")):
            PhotographerWebsiteSection.objects.create(photographer_website=self.website, section_type=key, display_order=index)
        self.content = {name: "Original website text" for name in section_required_fields(self.profile.website_theme, ("hero", "contact", "reviews"))}
        self.content.update(contact_email="public@example.test", hero_heading="Original website heading")
        self.website.theme_content = self.content
        self.website.hero_image.save("original.jpg", ContentFile(jpeg_bytes("red")), save=True)
        self.public = reverse("public-photographer-website", kwargs={"slug": self.profile.slug})
        self.publish = reverse("photographers:website-publish")
        self.edit = reverse("photographers:website-content")
        self.client.force_login(self.owner)

    def post_publish(self):
        response = self.client.post(self.publish, {"action": "publish"})
        self.assertEqual(response.status_code, 302)
        self.website.refresh_from_db()
        self.assertIn(PUBLISHED_KEY, self.website.theme_content)

    def draft(self, **changes):
        data = {**self.content, "website_theme": self.profile.website_theme, "action": "save_content", **changes}
        response = self.client.post(self.edit, data)
        self.assertEqual(response.status_code, 302, response.content[:1000])
        self.website.refresh_from_db()

class WebsitePublicationTests(PublicationFixture, TestCase):
    def test_publish_draft_republish_unpublish(self):
        self.assertEqual(self.client.get(self.public).status_code, 404)
        self.post_publish()
        original = self.website.theme_content[PUBLISHED_KEY]
        self.assertEqual(self.client.get(self.public).status_code, 200)
        self.draft(hero_subheading="Changed draft")
        self.assertEqual(self.website.theme_content[PUBLISHED_KEY], original)
        self.post_publish()
        self.assertEqual(self.website.theme_content[PUBLISHED_KEY]["content"]["hero_subheading"], "Changed draft")
        self.client.post(self.publish, {"action": "unpublish"})
        self.website.refresh_from_db()
        self.assertNotIn(PUBLISHED_KEY, self.website.theme_content)
        self.assertEqual(self.client.get(self.public).status_code, 404)
        self.draft(hero_subheading="Saved after unpublishing")
        self.assertNotIn(PUBLISHED_KEY, self.website.theme_content)

    def test_published_site_includes_shared_mobile_navigation(self):
        authored_intro = "A portrait studio serving families and local businesses."
        self.website.theme_content = {**self.content, "hero_subheading": authored_intro}
        self.website.save(update_fields=["theme_content"])
        self.post_publish()
        self.client.logout()
        response = self.client.get(self.public)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "css/showcase_mobile.css")
        self.assertContains(response, 'class="lumis-showcase-mobile-menu"')
        self.assertContains(response, 'aria-label="Mobile website navigation"')
        self.assertNotContains(response, "Sample website")
        self.assertNotContains(response, "Fictional demo")
        self.assertNotContains(response, 'class="showcase-service-mobile-details"')
        self.assertContains(response, "Original website heading")
        self.assertContains(response, authored_intro)
        self.assertContains(response, 'href="#contact"')

    def test_incomplete_draft_cannot_publish(self):
        self.website.theme_content = {}
        self.website.save(update_fields=["theme_content"])
        self.client.post(self.publish, {"action": "publish"})
        self.website.refresh_from_db()
        self.assertNotIn(PUBLISHED_KEY, self.website.theme_content)

    def test_anonymous_and_other_user_cannot_publish_owner_website(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.publish, {"action": "publish"}).status_code, 302)
        other = make_user(email="publication-other@example.test")
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.publish, {"action": "publish"}).status_code, 404)
        self.website.refresh_from_db()
        self.assertNotIn(PUBLISHED_KEY, self.website.theme_content)

    def test_publication_is_hidden_for_suspended_or_deactivated_owner(self):
        self.post_publish()
        self.client.logout()
        User = get_user_model()
        for status in (User.AccountStatus.SUSPENDED, User.AccountStatus.DEACTIVATED, User.AccountStatus.SCHEDULED_FOR_DELETION):
            User.objects.filter(pk=self.owner.pk).update(account_status=status)
            self.assertEqual(self.client.get(self.public).status_code, 404)
            self.assertEqual(self.client.get(reverse('public-photographer-booking', kwargs={'slug': self.profile.slug})).status_code, 404)
        User.objects.filter(pk=self.owner.pk).update(account_status=User.AccountStatus.ACTIVE)
        self.assertEqual(self.client.get(self.public).status_code, 200)

    def test_publication_does_not_accept_get_mutation(self):
        self.assertEqual(self.client.get(self.publish).status_code, 405)

    def test_replacing_draft_hero_preserves_published_asset(self):
        self.post_publish()
        old = self.website.hero_image.name
        storage = self.website.hero_image.storage
        self.draft(hero_image=SimpleUploadedFile("replacement.jpg", jpeg_bytes("blue"), content_type="image/jpeg"))
        self.assertNotEqual(self.website.hero_image.name, old)
        self.assertEqual(self.website.theme_content[PUBLISHED_KEY]["hero_image"], old)
        self.assertTrue(storage.exists(old))
        self.assertEqual(self.client.get(self.public).status_code, 200)
        self.post_publish()
        self.assertEqual(self.website.theme_content[PUBLISHED_KEY]["hero_image"], self.website.hero_image.name)

    def test_publishing_does_not_grant_private_gallery_access(self):
        gallery = Gallery.objects.create(photographer=self.profile, name="Private unpublished event",
            slug="private-publication-test", status=Gallery.Status.PUBLISHED, visibility=Gallery.Visibility.PRIVATE)
        GalleryPermission.objects.update_or_create(gallery=gallery, defaults={"view_gallery": True})
        self.post_publish()
        self.client.logout()
        response = self.client.get(self.public)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, gallery.name)
        self.assertEqual(self.client.get(reverse("galleries:stable_gallery_access", args=[gallery.public_id])).status_code, 302)


@skipUnlessDBFeature("has_select_for_update_nowait")
class WebsitePublicationConcurrencyTests(PublicationFixture, TransactionTestCase):
    def test_draft_request_serializes_with_unpublish(self):
        self.post_publish()
        entered, release, unpublish_started = Event(), Event(), Event()
        original = PhotographerWebsiteThemeForm.save_content
        other_client = Client()
        other_client.force_login(self.owner)

        def pause(form):
            entered.set()
            if not release.wait(20):
                raise TimeoutError("Publication test synchronization failed")
            return original(form)

        def save_draft():
            try:
                data = {**self.content, "website_theme": self.profile.website_theme,
                        "action": "save_content", "hero_subheading": "Concurrent draft"}
                return self.client.post(self.edit, data).status_code
            finally:
                connections.close_all()

        def unpublish():
            try:
                unpublish_started.set()
                return other_client.post(self.publish, {"action": "unpublish"}).status_code
            finally:
                connections.close_all()

        with patch.object(PhotographerWebsiteThemeForm, "save_content", pause), ThreadPoolExecutor(max_workers=2) as pool:
            save = pool.submit(save_draft)
            try:
                self.assertTrue(entered.wait(15))
                # A distinct PostgreSQL connection cannot acquire the website row
                # while the actual content request owns the mutation boundary.
                with self.assertRaises(DatabaseError), transaction.atomic():
                    PhotographerWebsiteProfile.objects.select_for_update(nowait=True).get(pk=self.website.pk)
                stop = pool.submit(unpublish)
                self.assertTrue(unpublish_started.wait(10))
            finally:
                release.set()
            self.assertEqual(save.result(timeout=30), 302)
            self.assertEqual(stop.result(timeout=30), 302)
        self.website.refresh_from_db()
        self.assertNotIn(PUBLISHED_KEY, self.website.theme_content)
        self.assertEqual(self.website.theme_content["hero_subheading"], "Concurrent draft")

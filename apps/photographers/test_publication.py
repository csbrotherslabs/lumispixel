"""Real request coverage of published snapshots and owner boundaries."""
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import PhotographerProfile, PhotographerWebsiteProfile, PhotographerWebsiteSection
from .forms import section_required_fields
from .publishing import PUBLISHED_KEY
from .tests import make_user


class WebsitePublicationTests(TestCase):
    def setUp(self):
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media))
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
        # A real stored object is sufficient for the renderer's URL generation.
        self.website.hero_image.save("original.jpg", ContentFile(b"test asset"), save=True)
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
        User.objects.filter(pk=self.owner.pk).update(account_status=User.AccountStatus.ACTIVE)
        self.assertEqual(self.client.get(self.public).status_code, 200)

    def test_publication_does_not_accept_get_mutation(self):
        self.assertEqual(self.client.get(self.publish).status_code, 405)

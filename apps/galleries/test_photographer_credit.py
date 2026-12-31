from types import SimpleNamespace as Record

from django.template import Context, Engine
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from apps.accounts.models import PhotographerProfile
from apps.photographers.publishing import PUBLISHED_KEY, THEME_DEFINITIONS


class Studio(Record):
    gallery_portrait_url = PhotographerProfile.gallery_portrait_url


class PhotographerCreditTests(SimpleTestCase):
    def setUp(self):
        self.published = {"theme": next(iter(THEME_DEFINITIONS)), "portrait": "published.jpg"}
        self.studio = Studio(
            gallery_website_url="/studio/",
            user=Record(can_login=True, email_verified=True, required_password_reset=False),
            website_profile=Record(theme_content={PUBLISHED_KEY: self.published}),
            profile_photo=Record(name="published.jpg", url="/photos/published.jpg"),
        )

    def render_credit(self, name="Magdalene Golomeke"):
        return render_to_string("galleries/components/photographer_credit.html", {
            "gallery_brand": name, "gallery": Record(photographer=self.studio),
        })

    def test_eligible_published_photo_and_safe_link(self):
        html = self.render_credit()
        self.assertIn('src="/photos/published.jpg"', html)
        self.assertIn('href="/studio/" target="_blank" rel="noopener noreferrer"', html)
        self.assertIn('title="Magdalene Golomeke"', html)

    def test_draft_or_restricted_photo_never_rendered(self):
        self.studio.profile_photo = Record(name="draft.jpg", url="/photos/draft.jpg")
        html = self.render_credit()
        self.assertNotIn("draft.jpg", html)
        self.assertIn("MG", html)
        self.published["portrait"] = "draft.jpg"
        self.studio.user.email_verified = False
        self.assertNotIn("<img", self.render_credit())
        self.studio.user.email_verified = True
        self.published["theme"] = "unknown-theme"
        self.assertNotIn("<img", self.render_credit())

    def test_no_website_or_no_brand(self):
        self.studio.gallery_website_url = ""
        html = self.render_credit("Ellis & Co")
        self.assertIn("Ellis &amp; Co", html)
        self.assertNotIn("<a ", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<svg", html)
        self.assertEqual(self.render_credit("").strip(), "")

    def test_credit_compiles_without_custom_tags_or_portrait_property(self):
        source = "galleries/components/photographer_credit.html"
        template = Engine.get_default().get_template(source)
        standalone = Engine().from_string(template.source)
        html = standalone.render(Context({
            "gallery_brand": "Magdalene  Golomeke",
            "gallery": Record(photographer=Record(gallery_website_url="/studio/")),
        }))
        self.assertIn("MG", html)
        self.assertIn('href="/studio/"', html)
        self.assertNotIn("<img", html)

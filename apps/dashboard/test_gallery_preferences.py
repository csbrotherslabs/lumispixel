from django import forms
from django.template.loader import render_to_string
from django.test import SimpleTestCase


class PreferencesFixture(forms.Form):
    booking = forms.IntegerField(initial=17)
    design_template = forms.CharField(initial="story")
    story_title = forms.CharField(initial="Portraits")
    story_description = forms.CharField(initial="Family photos")
    story_quote = forms.CharField(initial="A day together")


class GalleryPreferencesTests(SimpleTestCase):
    def setUp(self):
        self.html = render_to_string("photographer_workspace/galleries/settings.html", {
            "gallery": {"pk": 1, "name": "Family", "visibility": "private"},
            "general_form": PreferencesFixture(prefix="general"),
            "stable_gallery_url": "https://example.test/gallery/",
        })

    def test_expanded_panels_preserve_edit_fields(self):
        self.assertEqual(self.html.count('class="gs-panel"'), 6)
        self.assertNotIn("<details", self.html)
        for field in PreferencesFixture(prefix="general"):
            self.assertInHTML(str(field.as_hidden()), self.html)
        self.assertIn("Only invited clients", self.html)
        self.assertIn('value="https://example.test/gallery/"', self.html)

    def test_management_actions_use_distinct_confirmation_forms(self):
        for action in ("duplicate", "archive", "delete"):
            self.assertIn(f'data-confirm="{action}-dialog"', self.html)
            self.assertIn(f'id="{action}-dialog"', self.html)
            self.assertIn(f'name="action" value="{action}_gallery"', self.html)
        self.assertIn('name="action" value="save_settings"', self.html)
        self.assertEqual(self.html.count('method="post"'), 4)

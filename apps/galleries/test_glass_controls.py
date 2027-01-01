from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import SimpleTestCase


class GlassControlTests(SimpleTestCase):
    def test_controls_render_using_installed_template_libraries(self):
        gallery = SimpleNamespace(public_id="example-public-id")
        template = "galleries/components/glass_controls.html"
        viewer = render_to_string(template, {"gallery": gallery})
        preview = render_to_string(template, {"gallery": gallery, "is_photographer_preview": True})
        for html in (viewer, preview):
            self.assertRegex(html, r'data-glass-key="[0-9a-f]{32}"')
            self.assertNotIn(gallery.public_id, html)
        self.assertNotEqual(viewer, preview)
        self.assertIn('data-glass-key="sample-story"', render_to_string(template, {"sample": "story"}))
        self.assertIn('data-glass-key=""', render_to_string(template, {}))

from unittest.mock import Mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from .print_catalog import print_catalog


class GalleryWorkspaceRefreshTests(SimpleTestCase):
    def test_catalog_preserves_caller_scope_and_excludes_digital_products(self):
        scoped = Mock()
        result = print_catalog(scoped)
        scoped.filter.assert_called_once_with(
            active=True, product_type__in=("print", "canvas", "framed_print", "photo_album")
        )
        scoped.filter.return_value.prefetch_related.assert_called_once_with("variants")
        self.assertIs(result, scoped.filter.return_value.prefetch_related.return_value)

    def test_published_studio_link(self):
        html = render_to_string("galleries/components/studio_home.html", {
            "name": "A & B", "url": "/studio/example/",
        })
        self.assertIn('href="/studio/example/"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertIn("A &amp; B", html)

    def test_unpublished_studio_remains_text(self):
        html = render_to_string("galleries/components/studio_home.html", {
            "name": "A <B>", "url": "",
        })
        self.assertEqual(html.strip(), "A &lt;B&gt;")

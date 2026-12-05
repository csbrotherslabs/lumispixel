"""Homepage image references must resolve and decode before a release."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase
from PIL import Image


class HomepageImageAssetTests(SimpleTestCase):
    """Check even hidden and template-inert panels, including picture sources."""

    templates = (
        "index.html",
        "products.html",
        "for_photographers.html",
        "client_galleries.html",
        "ai_photo_search.html",
        "ai_editing_culling.html",
        "photographer_websites.html",
        "for_clients.html",
        "marketplace/find_photographer.html",
        "accounts/photo_access_guide.html",
        "components/public_ai_discovery_cards.html",
        "components/public_ai_production_cards.html",
        "base.html",
        "components/premium_cinematic_hero.html",
        "components/premium_platform_showcase.html",
        "components/premium_intelligence.html",
        "components/premium_workflow_story.html",
        "components/premium_gallery_showroom.html",
        "components/public_gallery_demo.html",
        "gallery_demo.html",
        "components/premium_marketplace_experience.html",
        "components/premium_closing_experience.html",
        "components/homepage_mobile_editorial.html",
        "partials/premium_home_navigation.html",
        "partials/footer.html",
        "partials/premium_public_footer.html",
        "partials/preloader.html",
        "partials/workspace_switcher.html",
        "notifications/_drawer.html",
    )
    static_image = re.compile(
        r"""\{%\s*static\s+['"]([^'"]+\.(?:webp|png|jpe?g|svg|gif|avif))['"]""",
        re.IGNORECASE,
    )

    def test_homepage_literal_image_assets_exist_and_decode(self):
        sources = {}
        for template in self.templates:
            content = (Path(settings.BASE_DIR) / "templates" / template).read_text(encoding="utf-8")
            for asset in self.static_image.findall(content):
                sources.setdefault(asset, []).append(template)
        self.assertGreaterEqual(len(sources), 40, "Unexpectedly incomplete image inventory")
        for asset, templates in sorted(sources.items()):
            with self.subTest(asset=asset, templates=templates):
                located = finders.find(asset)
                self.assertIsNotNone(located, f"Missing static image: {asset}")
                path = Path(located)
                self.assertGreater(path.stat().st_size, 0, f"Empty image: {asset}")
                if path.suffix.lower() != ".svg":
                    with Image.open(path) as image:
                        image.verify()
                    with Image.open(path) as image:
                        image.load()
                        self.assertGreater(image.width, 0)
                        self.assertGreater(image.height, 0)


    def test_marketing_artwork_and_retained_pattern(self):
        from xml.etree import ElementTree
        from apps.core.templatetags.marketing_artwork import FALLBACKS

        root = Path(settings.BASE_DIR) / "static" / "img" / "marketing"
        self.assertFalse(list((root / "heroes").glob("*.svg")))
        self.assertFalse(list((root / "products").glob("*.svg")))
        pattern = root / "patterns" / "editorial-contours.svg"
        self.assertIsNotNone(finders.find("img/marketing/patterns/editorial-contours.svg"))
        self.assertLess(pattern.stat().st_size, 20_000)
        tree = ElementTree.parse(pattern)
        self.assertEqual(tree.getroot().tag, "{http://www.w3.org/2000/svg}svg")
        for node in tree.iter():
            self.assertNotIn(node.tag.split("}")[-1], {"script", "foreignObject", "image"})
            for attribute, value in node.attrib.items():
                self.assertFalse(attribute.lower().startswith("on"))
                self.assertNotIn("url(", value.lower())
                self.assertNotIn(attribute.split("}")[-1], {"href", "src"})
        installed = []
        for slug, fallback in FALLBACKS.items():
            with self.subTest(slug=slug):
                path = finders.find(fallback)
                self.assertIsNotNone(path)
                with Image.open(path) as image:
                    image.verify()
                artwork = finders.find(f"img/marketing/products/{slug}.webp")
                if artwork:
                    installed.append(slug)
                    self.assertLess(Path(artwork).stat().st_size, 60_000)
                    with Image.open(artwork) as image:
                        self.assertEqual(image.format, "WEBP")
                        self.assertEqual(image.size, (512, 512))
                        image.verify()
        self.assertIn(len(installed), (0, len(FALLBACKS)), "Install all six artwork files together")

    def test_marketing_artwork_resolves_installed_file_or_existing_fallback(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from apps.core.templatetags import marketing_artwork as art

        slug = "client-galleries"
        preferred = f"img/marketing/products/{slug}.webp"
        fallback = art.FALLBACKS[slug]
        with patch.object(art, "staticfiles_storage", SimpleNamespace()):
            with patch.object(art.finders, "find", return_value=None):
                self.assertEqual(art.artwork_path(slug), fallback)
            with patch.object(art.finders, "find", return_value="installed.webp"):
                self.assertEqual(art.artwork_path(slug), preferred)
        with self.settings(DEBUG=False):
            with patch.object(art, "staticfiles_storage", SimpleNamespace(hashed_files={})):
                self.assertEqual(art.artwork_path(slug), fallback)
            with patch.object(art, "staticfiles_storage", SimpleNamespace(hashed_files={preferred: "hashed.webp"})):
                self.assertEqual(art.artwork_path(slug), preferred)

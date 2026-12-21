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
        "accounts/get_started.html",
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


    def test_retired_marketing_artwork_and_retained_pattern(self):
        from xml.etree import ElementTree

        root = Path(settings.BASE_DIR) / "static" / "img" / "marketing"
        self.assertFalse(list((root / "heroes").glob("*.svg")))
        self.assertFalse(list((root / "products").glob("*.svg")))
        self.assertFalse(list((root / "products").glob("*.webp")))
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

    def test_product_marketing_templates_have_no_retired_hero_art(self):
        paths = (
            "products.html", "for_photographers.html", "client_galleries.html",
            "ai_photo_search.html", "ai_editing_culling.html", "photographer_websites.html",
            "for_clients.html", "marketplace/find_photographer.html", "accounts/photo_access_guide.html",
        )
        for name in paths:
            with self.subTest(template=name):
                source = (Path(settings.BASE_DIR) / "templates" / name).read_text(encoding="utf-8")
                self.assertNotIn("lpp-marketing-hero-art", source)
                self.assertNotIn("marketing_artwork", source)
                self.assertNotIn("img/marketing/products/", source)

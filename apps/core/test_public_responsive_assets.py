from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from PIL import Image

from apps.core.public_responsive_assets import MANIFEST, variant_name
from apps.core.templatetags.public_responsive import public_srcset


class ResponsivePublicAssetTests(SimpleTestCase):
    def test_generation_preserves_original_and_fallback(self):
        source = "img/logo.png"
        targets = {source: ((180, 360, 1200), None)}
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=directory, DEBUG=True):
            root = Path(directory) / "static"
            path = root / source
            path.parent.mkdir(parents=True)
            Image.new("RGBA", (800, 400), (20, 40, 60, 150)).save(path, compress_level=0)
            original = path.read_bytes()
            with patch("apps.core.management.commands.build_public_responsive_assets.TARGETS", targets), \
                 patch("apps.core.templatetags.public_responsive.TARGETS", targets), \
                 patch("apps.core.templatetags.public_responsive.static", side_effect=lambda name: "/static/" + name):
                self.assertEqual(public_srcset({}, source), "")
                call_command("build_public_responsive_assets", stdout=StringIO())
                self.assertFalse((root / MANIFEST).exists())
                call_command("build_public_responsive_assets", "--apply", stdout=StringIO())
                call_command("build_public_responsive_assets", "--check", stdout=StringIO())
                self.assertEqual(path.read_bytes(), original)
                result = public_srcset({}, source)
                self.assertIn("180w", result)
                self.assertIn("360w", result)
                self.assertIn("800w", result)
                self.assertNotIn("1200w", result)
                with Image.open(root / variant_name(source, 180)) as image:
                    self.assertEqual(image.size, (180, 90))
                    self.assertEqual(image.getpixel((0, 0))[3], 150)
                (root / variant_name(source, 180)).unlink()
                self.assertNotIn("180w", public_srcset({}, source))
                with self.assertRaises(CommandError):
                    call_command("build_public_responsive_assets", "--check", stdout=StringIO())


    def test_native_width_hero_candidate_replaces_original_only_in_srcset(self):
        source = "img/landing/gallery/hero-ai-photography-platform-mobile.webp"
        targets = {source: ((120, 240), 84)}
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=directory, DEBUG=True):
            root = Path(directory) / "static"
            path = root / source
            path.parent.mkdir(parents=True)
            # Lossless varied pixels give a robust recompression opportunity.
            image = Image.new("RGB", (240, 360))
            image.putdata([((i * 73) % 256, (i * 31 + i // 240) % 256,
                            (i * 13 + i // 17) % 256) for i in range(240 * 360)])
            image.save(path, "WEBP", lossless=True)
            original = path.read_bytes()
            with patch("apps.core.management.commands.build_public_responsive_assets.TARGETS", targets), \
                 patch("apps.core.templatetags.public_responsive.TARGETS", targets), \
                 patch("apps.core.templatetags.public_responsive.static", side_effect=lambda name: "/static/" + name):
                call_command("build_public_responsive_assets", "--apply", stdout=StringIO())
                call_command("build_public_responsive_assets", "--check", stdout=StringIO())
                result = public_srcset({}, source)
                self.assertIn(variant_name(source, 240) + " 240w", result)
                self.assertNotIn("/static/" + source + " 240w", result)
                self.assertEqual(path.read_bytes(), original)
                (root / variant_name(source, 240)).unlink()
                self.assertIn("/static/" + source + " 240w", public_srcset({}, source))

    def test_favicon_derivatives_are_exact_png_and_preserve_original(self):
        from apps.core.public_responsive_assets import FAVICON_SOURCE
        from apps.core.templatetags.public_responsive import public_favicon
        source = FAVICON_SOURCE
        targets = {source: ((32, 180), None)}
        with TemporaryDirectory() as directory, override_settings(BASE_DIR=directory, DEBUG=True):
            root = Path(directory) / "static"
            path = root / source
            path.parent.mkdir(parents=True)
            Image.new("RGBA", (222, 222), (40, 60, 90, 120)).save(path, compress_level=0)
            original = path.read_bytes()
            with patch("apps.core.management.commands.build_public_responsive_assets.TARGETS", targets), \
                 patch("apps.core.templatetags.public_responsive.TARGETS", targets), \
                 patch("apps.core.templatetags.public_responsive.static", side_effect=lambda name: "/static/" + name):
                self.assertEqual(public_favicon({}, 32), "")
                call_command("build_public_responsive_assets", "--apply", stdout=StringIO())
                call_command("build_public_responsive_assets", "--check", stdout=StringIO())
                for width in (32, 180):
                    name = variant_name(source, width)
                    self.assertEqual(public_favicon({}, width), "/static/" + name)
                    with Image.open(root / name) as image:
                        self.assertEqual(image.format, "PNG")
                        self.assertEqual(image.size, (width, width))
                        self.assertIn("A", image.getbands())
                self.assertEqual(path.read_bytes(), original)
                (root / variant_name(source, 32)).unlink()
                self.assertEqual(public_favicon({}, 32), "")

    def test_homepage_below_fold_sources_are_registered_and_lazy(self):
        import re
        from apps.core.public_responsive_assets import TARGETS, FULL_WIDTH_SOURCES

        root = Path(settings.BASE_DIR)
        sections = (
            "homepage_mobile_editorial", "premium_gallery_showroom",
            "premium_intelligence", "premium_workflow_story",
            "premium_marketplace_experience", "premium_platform_showcase",
            "premium_closing_experience",
        )
        for section in sections:
            with self.subTest(section=section):
                source = (root / "templates/components" / (section + ".html")).read_text(encoding="utf-8")
                images = re.findall(r"<img\b[^>]*>", source)
                self.assertTrue(images)
                for image in images:
                    path = re.search(r"""src="{% static '([^']+)' %}""", image).group(1)
                    self.assertIn(path, TARGETS)
                    self.assertNotIn(path, FULL_WIDTH_SOURCES)
                    self.assertTrue((root / "static" / path).is_file(), path)
                    self.assertIn("{% public_srcset '" + path + "' as responsive_set %}", source)
                    self.assertIn('srcset="{{ responsive_set }}"', image)
                    self.assertIn('sizes="', image)
                    self.assertIn('loading="lazy"', image)
                    self.assertIn('fetchpriority="low"', image)
                    self.assertIn('decoding="async"', image)
                    self.assertNotIn('fetchpriority="high"', image)
        for name in ("standard-filterable", "story", "masonry", "cinematic"):
            widths, quality = TARGETS[
                "img/photographers/gallery/lumispixel-gallery-" + name + "-preview.webp"
            ]
            self.assertIn(480, widths)
            self.assertIn(560, widths)
            self.assertEqual(quality, 86)
        mobile = (root / "templates/components/homepage_mobile_editorial.html").read_text(encoding="utf-8")
        self.assertIn("min(300px, calc(78vw - 36px))", mobile)
        self.assertIn("min(520px, calc(100vw - 36px))", mobile)

    def test_get_started_closing_image_candidates_preserve_original_fallback(self):
        from apps.core.public_responsive_assets import TARGETS
        source = "img/landing/gallery/destination-canyon-sunset.webp"
        widths, quality = TARGETS[source]
        self.assertTrue({320, 480, 560, 640, 720, 768, 960, 1200}.issubset(widths))
        self.assertEqual(quality, 78)
        root = Path(settings.BASE_DIR)
        entry = (root / "templates/accounts/get_started.html").read_text(encoding="utf-8")
        base = (root / "templates/base.html").read_text(encoding="utf-8")
        self.assertIn("src=\"{% static '" + source + "' %}\"", entry)
        self.assertIn('sizes="100vw"', entry)
        self.assertIn('imagesizes="100vw"', base)
        self.assertIn('fetchpriority="auto"', entry)
        self.assertIn('fetchpriority="high" media="(min-width: 768px)" {% if entry_closing_set %}', base)

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from PIL import Image

from .management.commands.optimize_public_assets import candidate


class PublicAssetOptimizationTests(SimpleTestCase):
    def test_candidate_preserves_aspect_ratio_and_alpha(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "logo.png"
            Image.new("RGBA", (800, 400), (255, 255, 255, 100)).save(path)
            result = candidate(path, 400, None)
            with Image.open(BytesIO(result)) as optimized:
                self.assertEqual(optimized.size, (400, 200))
                self.assertEqual(optimized.mode, "RGBA")
                self.assertEqual(optimized.getpixel((0, 0))[3], 100)

    def test_dry_run_never_replaces_asset_and_apply_requires_savings(self):
        from io import StringIO

        with TemporaryDirectory() as directory, override_settings(BASE_DIR=directory):
            path = Path(directory) / "static" / "sample.webp"
            path.parent.mkdir()
            Image.new("RGB", (1600, 800), "blue").save(path, "WEBP", lossless=True)
            original = path.read_bytes()
            with patch("apps.core.management.commands.optimize_public_assets.TARGETS",
                       {"sample.webp": (400, 82)}):
                output = StringIO()
                call_command("optimize_public_assets", stdout=output)
                self.assertEqual(path.read_bytes(), original)
                self.assertIn("Dry run only", output.getvalue())
                call_command("optimize_public_assets", "--apply", stdout=output)
                self.assertLessEqual(path.stat().st_size, len(original))

    def test_apply_replaces_large_candidate_and_keeps_original_for_small_gain(self):
        from io import StringIO

        with TemporaryDirectory() as directory, override_settings(BASE_DIR=directory):
            root = Path(directory) / "static"
            root.mkdir()
            large = root / "large.png"
            small = root / "small.png"
            # A deliberately oversized, uncompressed PNG gives a deterministic
            # real compression opportunity, unlike a tiny already-encoded file.
            Image.new("RGBA", (800, 400), (24, 45, 67, 150)).save(large, compress_level=0)
            Image.new("RGBA", (10, 10), (24, 45, 67, 150)).save(small, optimize=True)
            old_large_size = large.stat().st_size
            old_small = small.read_bytes()
            with patch("apps.core.management.commands.optimize_public_assets.TARGETS",
                       {"large.png": (400, None), "small.png": (400, None)}):
                call_command("optimize_public_assets", "--apply", stdout=StringIO())
            self.assertLess(large.stat().st_size, old_large_size * 0.85)
            with Image.open(large) as result:
                self.assertEqual(result.size, (400, 200))
                self.assertEqual(result.getpixel((0, 0))[3], 150)
            self.assertEqual(small.read_bytes(), old_small)

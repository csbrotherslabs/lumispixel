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

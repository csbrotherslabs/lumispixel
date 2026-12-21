"""Opt-in, local optimization of checked-in public marketing assets."""
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from PIL import Image, ImageOps

# Only public marketing files; never user uploads or private gallery images.
TARGETS = {
    "img/landing/gallery/hero-ai-photography-platform-mobile.webp": (1440, 82),
    "img/landing/gallery/hero-client-photo-discovery-mobile.webp": (1440, 82),
    "img/landing/gallery/hero-photographer-marketplace-mobile.webp": (1440, 84),
    "img/landing/gallery/marketplace-sample-portraits.webp": (1200, 84),
    "img/landing/gallery/photo-match-event-result-01.webp": (1200, 84),
    "img/landing/gallery/photo-match-event-result-02.webp": (1200, 84),
    "img/landing/gallery/photo-match-event-result-03.webp": (1200, 84),
    "img/landing/gallery/photo-match-portrait-triptych.webp": (1200, 84),
    "img/lumis_logo_v1.png": (768, None),
}


def candidate(source, max_edge, quality):
    with Image.open(source) as original:
        if getattr(original, "n_frames", 1) != 1:
            raise ValueError("Animated assets are not supported")
        image = ImageOps.exif_transpose(original)
        image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        output = BytesIO()
        options = {}
        if original.info.get("icc_profile"):
            options["icc_profile"] = original.info["icc_profile"]
        if source.suffix.lower() == ".webp":
            image.save(output, "WEBP", quality=quality, method=6, **options)
        else:
            image.save(output, "PNG", optimize=True, **options)
        payload = output.getvalue()
    with Image.open(BytesIO(payload)) as check:
        check.load()
        if check.size != image.size:
            raise ValueError("Unexpected dimensions after encoding")
    return payload


class Command(BaseCommand):
    help = "Report potential public image savings; --apply replaces only smaller, validated candidates."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write smaller candidates to source assets after all candidates validate.")

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "static"
        candidates = []
        before = after = 0
        for name, (max_edge, quality) in TARGETS.items():
            path = root / name
            try:
                size = path.stat().st_size
                payload = candidate(path, max_edge, quality)
            except (OSError, ValueError) as exc:
                raise CommandError(f"{name}: {exc}") from exc
            # Avoid repeated lossy re-encoding for marginal gains.
            use = len(payload) <= size * 0.85
            result_size = len(payload) if use else size
            before += size
            after += result_size
            if use:
                candidates.append((path, payload))
            self.stdout.write(f"{name}: {size:,} -> {result_size:,} bytes")
        self.stdout.write(f"Total: {before:,} -> {after:,} bytes; savings {before - after:,} bytes")
        if not options["apply"]:
            self.stdout.write("Dry run only. Use --apply on a clean Git working tree, then visually review the assets.")
            return
        for path, payload in candidates:
            temporary = path.with_name(path.name + ".hp12.tmp")
            try:
                temporary.write_bytes(payload)
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        self.stdout.write(self.style.SUCCESS(f"Updated {len(candidates)} assets. Review and commit them before deployment."))

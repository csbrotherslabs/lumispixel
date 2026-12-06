"""Build public responsive derivatives without replacing any source image."""
import hashlib
import json
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from PIL import Image, ImageOps

from apps.core.public_responsive_assets import MANIFEST, TARGETS, allowed_width, variant_format, variant_name


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def build_variant(original, width, quality, *, image_format="WEBP"):
    height = max(1, round(original.height * width / original.width))
    image = original.resize((width, height), Image.Resampling.LANCZOS)
    out = BytesIO()
    options = {}
    if original.info.get("icc_profile"):
        options["icc_profile"] = original.info["icc_profile"]
    if image_format == "PNG":
        options["optimize"] = True
    else:
        options["method"] = 6
        if quality is None:
            options["lossless"] = True
        else:
            options["quality"] = quality
    image.save(out, image_format, **options)
    data = out.getvalue()
    with Image.open(BytesIO(data)) as decoded:
        decoded.load()
        if decoded.format != image_format or decoded.size != (width, height):
            raise ValueError("Unexpected derivative dimensions")
        if "A" in image.getbands() and "A" not in decoded.getbands():
            raise ValueError("Derivative lost transparency")
    return data, height


def atomic_write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(payload)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class Command(BaseCommand):
    help = "Generate responsive public WebP and PNG favicon derivatives; dry run by default."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--apply", action="store_true")
        mode.add_argument("--check", action="store_true")

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "static"
        manifest_path = root / MANIFEST
        if options["check"]:
            self.check_manifest(root, manifest_path)
            return
        assets, pending = {}, []
        try:
            for source, (widths, quality) in TARGETS.items():
                raw = (root / source).read_bytes()
                with Image.open(BytesIO(raw)) as file:
                    if getattr(file, "n_frames", 1) != 1:
                        raise ValueError(f"Animated source: {source}")
                    original = ImageOps.exif_transpose(file)
                    if original.mode not in ("RGB", "RGBA"):
                        original = original.convert("RGBA" if "transparency" in original.info else "RGB")
                    entry = {"width": original.width, "height": original.height,
                             "sha256": digest(raw), "variants": []}
                    for width in widths:
                        if not allowed_width(source, width, original.width):
                            continue
                        payload, height = build_variant(original, width, quality,
                                                        image_format=variant_format(source))
                        # Never publish a candidate that is larger than its source.
                        if len(payload) >= len(raw) * .95:
                            continue
                        name = variant_name(source, width)
                        entry["variants"].append({"path": name, "width": width, "height": height,
                                                   "bytes": len(payload), "sha256": digest(payload)})
                        pending.append((root / name, payload))
                        self.stdout.write(f"{source}: {width}w {len(payload):,} bytes vs {len(raw):,}")
                    assets[source] = entry
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{len(assets)} sources; {len(pending)} smaller derivatives.")
        if not options["apply"]:
            self.stdout.write("Dry run only. Use --apply to write derivatives and manifest.")
            return
        for path, payload in pending:
            atomic_write(path, payload)
        atomic_write(manifest_path, (json.dumps({"version": 1, "assets": assets},
                                               indent=2, sort_keys=True) + "\n").encode("utf-8"))
        self.stdout.write(self.style.SUCCESS("Generated responsive assets. Originals unchanged."))

    def check_manifest(self, root, manifest_path):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            assets = manifest["assets"]
            if manifest["version"] != 1 or set(assets) != set(TARGETS):
                raise ValueError("Responsive asset registry changed; regenerate.")
            for source, entry in assets.items():
                raw = (root / source).read_bytes()
                if digest(raw) != entry["sha256"]:
                    raise ValueError(f"Source changed: {source}")
                with Image.open(BytesIO(raw)) as original:
                    if ImageOps.exif_transpose(original).size != (entry["width"], entry["height"]):
                        raise ValueError(f"Source dimensions changed: {source}")
                seen = set()
                for variant in entry["variants"]:
                    width = variant["width"]
                    if width in seen or width not in TARGETS[source][0] or not allowed_width(source, width, entry["width"]):
                        raise ValueError(f"Unexpected width: {source}")
                    seen.add(width)
                    if variant["path"] != variant_name(source, width):
                        raise ValueError(f"Unexpected path: {source}")
                    data = (root / variant["path"]).read_bytes()
                    if (digest(data) != variant["sha256"] or len(data) != variant["bytes"]
                            or len(data) >= len(raw) * .95):
                        raise ValueError(f"Invalid derivative: {variant['path']}")
                    with Image.open(BytesIO(data)) as image:
                        image.load()
                        if (image.format != variant_format(source) or
                                image.size != (width, max(1, round(entry["height"] * width / entry["width"])))):
                            raise ValueError(f"Invalid dimensions: {variant['path']}")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(f"Responsive assets not ready: {exc}") from exc
        self.stdout.write(self.style.SUCCESS("Responsive asset manifest verified."))

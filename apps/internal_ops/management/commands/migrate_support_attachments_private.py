"""Verified local support attachment cutover; dry run unless explicitly applied."""
import hashlib
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from apps.internal_ops.models import SupportTicketAttachment
from apps.internal_ops.support_storage import SupportAttachmentStorage


def digest(stream):
    result = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        result.update(chunk)
    return result.hexdigest()


class Command(BaseCommand):
    help = "Audit or copy local support attachments into private media. Optionally remove verified legacy originals."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--remove-legacy", action="store_true")

    def handle(self, *args, **options):
        if settings.USER_UPLOAD_STORAGE_BACKEND != "local":
            raise CommandError("This command is for local storage. Existing B2 keys are unchanged.")
        if options["remove_legacy"] and not options["apply"]:
            raise CommandError("--remove-legacy requires --apply.")
        storage = SupportAttachmentStorage()
        destination = storage.backend()
        source_root = Path(settings.MEDIA_ROOT).resolve()
        checked = copied = missing = 0
        removable = []
        for name in SupportTicketAttachment.objects.values_list("file", flat=True).distinct().iterator(chunk_size=200):
            name = storage._name(name)
            source = source_root / name
            if source.is_symlink() or not source.resolve().is_relative_to(source_root):
                raise CommandError("Unsafe legacy support attachment path.")
            source_exists = source.is_file()
            target_exists = destination.exists(name)
            if not source_exists and not target_exists:
                missing += 1
                continue
            if source_exists:
                with source.open("rb") as stream:
                    expected = digest(stream)
                if not target_exists and options["apply"]:
                    with source.open("rb") as stream:
                        saved = destination.save(name, File(stream))
                    if saved != name:
                        raise CommandError("Concurrent destination collision. Rerun to verify.")
                    copied += 1
                    target_exists = True
                if target_exists:
                    with destination.open(name, "rb") as stream:
                        if digest(stream) != expected:
                            raise CommandError("Private destination does not match legacy file; no originals removed.")
                    removable.append(source)
            checked += 1
        self.stdout.write(f"Referenced files checked: {checked}; copied: {copied}; missing: {missing}.")
        if missing:
            raise CommandError("Missing referenced support attachments. Restore before cutover.")
        if options["remove_legacy"]:
            # Only remove verified referenced originals after the entire audit passes.
            for source in removable:
                source.unlink()
            self.stdout.write(f"Removed {len(removable)} verified legacy originals.")
        else:
            self.stdout.write("Legacy originals retained; block public access before cutover.")

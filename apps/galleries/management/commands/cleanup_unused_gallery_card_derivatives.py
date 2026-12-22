"""Dry-run by default. Remove only live non-cover 960px WebP variants in dev."""
from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.galleries.card_derivatives import selected_card_photo
from apps.galleries.derivatives import derivative_name
from apps.galleries.models import Gallery, GalleryPhoto
from apps.galleries.object_keys import validate_gallery_record_name
from apps.galleries.storage import gallery_photo_storage


def card_key(photo):
    return validate_gallery_record_name(
        derivative_name(photo.owned_file_name(), "card"),
        photographer_id=photo.photographer_id, gallery_id=photo.gallery_id,
    )


class Command(BaseCommand):
    help = "Audit unused photo card WebPs in development B2; opt in to deletion only while dev is quiescent."

    def add_arguments(self, parser):
        parser.add_argument("--gallery-id", type=int)
        parser.add_argument("--after-id", type=int, default=0)
        parser.add_argument("--limit", type=int, default=250)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--confirm-quiesced", action="store_true",
                            help="Confirm all dev web, Celery and Beat writers are stopped and queues drained.")

    def handle(self, *args, **options):
        if settings.GALLERY_STORAGE_ENVIRONMENT != "dev" or settings.GALLERY_STORAGE_BACKEND != "b2":
            raise CommandError("This command is restricted to development B2 storage.")
        apply = options["apply"]
        if apply and not options["confirm_quiesced"]:
            raise CommandError("Stop all dev writers, drain queues, and explicitly pass --confirm-quiesced.")
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Limit must be between 1 and 1000.")
        storage = gallery_photo_storage()
        if storage.location.rstrip("/") != "private/dev":
            raise CommandError("Unexpected storage prefix; refusing operation.")

        photos = GalleryPhoto.objects.filter(
            gallery__deleted_at__isnull=True, pk__gt=options["after_id"]
        ).exclude(file="").order_by("pk")
        if options["gallery_id"] is not None:
            photos = photos.filter(gallery_id=options["gallery_id"])

        counters = {"scanned": 0, "preserved": 0, "would_delete": 0,
                    "deleted": 0, "missing": 0, "skipped": 0}
        last = options["after_id"]
        seen = set()
        self.stdout.write("APPLY: development card variants only" if apply else "DRY RUN: no objects will be deleted")
        for photo_id, gallery_id in photos.values_list("pk", "gallery_id")[:limit]:
            last = photo_id
            counters["scanned"] += 1
            # Reload under the parent lock before inspecting/removing any object.
            # Operators must also quiesce all writers for apply, since not every
            # legacy mutation path acquires this lock.
            with transaction.atomic():
                galleries = Gallery.objects.filter(pk=gallery_id, deleted_at__isnull=True)
                if apply:
                    galleries = galleries.select_for_update()
                gallery = galleries.first()
                photo = GalleryPhoto.objects.filter(pk=photo_id, gallery_id=gallery_id).first() if gallery else None
                if photo is None:
                    counters["skipped"] += 1
                    continue
                try:
                    key = card_key(photo)
                    selected = selected_card_photo(gallery)
                    protected_key = card_key(selected) if selected else None
                except (SuspiciousFileOperation, ValueError):
                    # Invalid/legacy keys or inconsistent ownership: fail closed.
                    counters["skipped"] += 1
                    continue
                if key in seen:
                    continue
                seen.add(key)
                if key == protected_key:
                    counters["preserved"] += 1
                    continue
                if not storage.exists(key):
                    counters["missing"] += 1
                    continue
                if apply:
                    storage.delete(key)
                    counters["deleted"] += 1
                else:
                    counters["would_delete"] += 1
        self.stdout.write(" ".join(f"{name}={value}" for name, value in counters.items()))
        self.stdout.write(f"Last scanned photo ID: {last}. Resume with --after-id {last}.")

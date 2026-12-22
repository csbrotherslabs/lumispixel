"""Repair only the current gallery card cover, in bounded gallery batches."""
from django.core.management.base import BaseCommand, CommandError

from apps.galleries.card_derivatives import selected_card_photo
from apps.galleries.cover_derivatives import cover_media_name
from apps.galleries.derivatives import derivative_name
from apps.galleries.models import Gallery
from apps.galleries.storage import gallery_photo_storage
from apps.galleries.tasks import generate_gallery_cover_derivatives


class Command(BaseCommand):
    help = "Queue missing 960px gallery card covers only; existing photo derivatives are untouched."

    def add_arguments(self, parser):
        parser.add_argument("--gallery-id", type=int)
        parser.add_argument("--after-id", type=int, default=0)
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Limit must be between 1 and 1000.")
        galleries = Gallery.objects.filter(deleted_at__isnull=True, pk__gt=options["after_id"]).order_by("pk")
        if options["gallery_id"] is not None:
            galleries = galleries.filter(pk=options["gallery_id"])
        storage = gallery_photo_storage()
        scanned = queued = skipped = 0
        last = options["after_id"]
        for gallery in galleries[:limit]:
            last = gallery.pk
            scanned += 1
            if gallery.cover_image:
                name = derivative_name(cover_media_name(gallery), "thumbnail")
            else:
                photo = selected_card_photo(gallery)
                if photo is None:
                    skipped += 1
                    continue
                name = derivative_name(photo.owned_file_name(), "card")
            if not storage.exists(name):
                generate_gallery_cover_derivatives.delay(gallery.pk)
                queued += 1
        self.stdout.write(f"Scanned {scanned} galleries; queued {queued}; no cover {skipped}; last gallery ID: {last}. "
                          f"Resume with --after-id {last}.")

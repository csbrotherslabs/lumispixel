from django.core.management.base import BaseCommand, CommandError

from apps.galleries.cover_audit import audit_batch, uploaded_covers


class Command(BaseCommand):
    help = "Check uploaded cover variants. Read-only unless --repair is supplied."

    def add_arguments(self, parser):
        parser.add_argument("--gallery-id", type=int)
        parser.add_argument("--repair", action="store_true", help="Queue missing variants via Celery.")

    def handle(self, *args, **options):
        covers = uploaded_covers()
        if options["gallery_id"] is not None:
            covers = covers.filter(pk=options["gallery_id"])
        enqueue = None
        if options["repair"]:
            from apps.galleries.tasks import generate_gallery_cover_derivatives
            enqueue = generate_gallery_cover_derivatives.delay
        result = audit_batch(covers.iterator(chunk_size=100), enqueue=enqueue, report=self.stdout.write)
        self.stdout.write("Checked {checked}, missing {missing}, queued {queued}, failed {failed}".format(**result))
        if options["gallery_id"] is not None and not result["checked"]:
            raise CommandError("No active uploaded cover for that gallery.")
        if result["failed"] or (result["missing"] and not enqueue):
            raise CommandError("Cover audit incomplete or missing variants detected.")

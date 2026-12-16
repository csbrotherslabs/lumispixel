from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from apps.internal_ops.reliability_history import capture


class Command(BaseCommand):
    help = "Capture bounded reliability rollups; optional recent UTC hour repair."

    def add_arguments(self, parser):
        parser.add_argument("--repair-end", help="ISO UTC hour, within five days of now")

    def handle(self, *args, **options):
        try:
            repair = datetime.fromisoformat(options["repair_end"]) if options["repair_end"] else None
            result = capture(repair_end=repair)
        except ValueError:
            raise CommandError("Invalid repair window or aggregation batch bound.")
        self.stdout.write(str(result))

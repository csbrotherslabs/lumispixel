from django.core.management.base import BaseCommand
from apps.internal_ops.monitoring_engine import prune


class Command(BaseCommand):
    help = "Remove a bounded batch of expired IW11 evidence, retaining latest observations."

    def handle(self, *args, **options):
        observations, runs = prune()
        self.stdout.write(f"Removed {observations} observations and {runs} execution records.")

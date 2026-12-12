from django.core.management.base import BaseCommand
from apps.internal_ops.customer_command import refresh_customer_command


class Command(BaseCommand):
    help = "Explicitly refresh the IW6 customer command center aggregate snapshot."

    def handle(self, *args, **options):
        observed = refresh_customer_command()
        self.stdout.write(self.style.SUCCESS(f"Customer snapshot refreshed at {observed.isoformat()}"))

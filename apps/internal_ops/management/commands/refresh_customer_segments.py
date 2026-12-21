from django.core.management.base import BaseCommand
from apps.internal_ops.customer_segments import refresh_customer_segments

class Command(BaseCommand):
    help="Refresh versioned operational customer segments (aggregate only)."
    def handle(self,*args,**options):
        observed=refresh_customer_segments()
        self.stdout.write(self.style.SUCCESS(f"Customer segment snapshot refreshed at {observed.isoformat()}"))

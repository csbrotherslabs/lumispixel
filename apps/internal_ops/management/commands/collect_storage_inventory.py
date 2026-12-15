"""Explicit read-only collection; no automatic production scheduling."""
import os
import boto3
from botocore.config import Config
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.internal_ops.storage_inventory import collect_inventory, MAX_PAGES


class Command(BaseCommand):
    help = "Collect bounded B2 gallery version inventory using dedicated listing-only credentials."

    def add_arguments(self, parser):
        parser.add_argument("--max-pages", type=int, default=20)

    def handle(self, *args, **options):
        if settings.GALLERY_STORAGE_BACKEND != "b2":
            raise CommandError("Inventory collection requires the B2 gallery backend.")
        if not 1 <= options["max_pages"] <= MAX_PAGES:
            raise CommandError("Invalid inventory page budget.")
        key=os.getenv("IW10_B2_INVENTORY_KEY_ID")
        secret=os.getenv("IW10_B2_INVENTORY_APPLICATION_KEY")
        if not key or not secret or key==settings.B2_ACCESS_KEY_ID:
            raise CommandError("Configure separate B2 listing-only inventory credentials.")
        client=boto3.client("s3",aws_access_key_id=key,aws_secret_access_key=secret,
            endpoint_url=settings.B2_ENDPOINT_URL,region_name=settings.B2_REGION,
            config=Config(connect_timeout=3,read_timeout=10,retries={"mode":"standard","total_max_attempts":2}))
        try:
            status=collect_inventory(client,max_pages=options["max_pages"])
        finally:
            client.close()
        self.stdout.write(f"Gallery inventory observation: {status}")
        if status=="unavailable":
            raise CommandError("Provider inventory unavailable; inspect listing permissions outside this command.")

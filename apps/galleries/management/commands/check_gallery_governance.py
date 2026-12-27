"""Read-only preflight. No identifiers, subject details, storage keys or provider calls."""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import F, Q

from apps.galleries.models import GalleryDeletionRequest, GalleryStorageDeletion
from apps.internal_ops.models import Department


FLAGS = ("GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", "GALLERY_DELETION_REQUESTS_ENABLED",
         "GALLERY_DELETION_EXECUTION_ENABLED", "GALLERY_ASSET_REMOVAL_ENABLED")


class Command(BaseCommand):
    help = "Report gallery governance configuration and ledger blockers without making changes."

    def add_arguments(self, parser):
        parser.add_argument("--strict", action="store_true", help="Return nonzero for detected blockers.")

    def handle(self, *args, **options):
        blockers = []
        flags = {name: getattr(settings, name, False) for name in FLAGS}
        if any(type(value) is not bool for value in flags.values()):
            blockers.append("invalid_flag_type")
        ownership, requests, execution, assets = (value is True for value in flags.values())
        if (requests and not ownership) or ((execution or assets) and not requests):
            blockers.append("inconsistent_flags")
        if connection.vendor != "postgresql" or not connection.features.has_select_for_update:
            blockers.append("postgresql_required")
        counts = {}
        if ("galleries", "0055_asset_scope") not in MigrationRecorder(connection).applied_migrations():
            blockers.append("asset_scope_migration_missing")
        else:
            if not Department.objects.filter(code="executive").exists():
                blockers.append("provisioning_lock_missing")
            pending = GalleryStorageDeletion.objects.filter(completed_at__isnull=True)
            proposals = GalleryDeletionRequest.objects.filter(status__in=GalleryDeletionRequest.OPEN_STATES)
            counts.update(
                open_requests=proposals.count(),
                open_asset_requests=proposals.filter(asset_scope__isnull=False).count(),
                stale_requests=proposals.filter(
                    Q(gallery__isnull=True) | ~Q(ownership_revision=F("gallery__ownership_revision"))
                    | ~Q(gallery_public_id=F("gallery__public_id")) | ~Q(studio_id=F("gallery__photographer_id"))
                ).count(),
                pending_cleanup=pending.count(),
                exhausted_cleanup=pending.filter(attempts__gte=settings.GALLERY_STORAGE_DELETION_MAX_ATTEMPTS).count(),
            )
            for name in ("stale_requests", "exhausted_cleanup"):
                if counts[name]:
                    blockers.append(name)
        self.stdout.write(json.dumps({
            "flags": {name: value is True for name, value in flags.items()},
            "counts": counts, "blockers": blockers,
        }, sort_keys=True))
        if options["strict"] and blockers:
            raise CommandError("Gallery governance preflight detected blockers.")

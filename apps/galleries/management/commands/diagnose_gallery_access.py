"""Report effective feature gates without touching the database or storage."""
import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.galleries.ownership_flags import management_enabled


class Command(BaseCommand):
    help = "Show why normal local gallery ownership is on or off. No database access."
    requires_system_checks = []

    def handle(self, *args, **options):
        ordinary = settings.SETTINGS_MODULE == "config.settings"
        reasons = list(settings.GALLERY_LOCAL_BLOCKERS)
        stage = os.environ.get("LUMISPIXEL_GALLERY_STAGE")
        if ordinary and stage == "off":
            reasons.append("explicit_stage_off")
        if ordinary and not reasons and not management_enabled():
            reasons.append("ownership_overridden_after_settings_load")
        self.stdout.write(json.dumps({
            "normal_settings": ordinary,
            "local_blockers": reasons,
            "stage_override": stage if ordinary else "separate_profile",
            "ownership": management_enabled(),
            "deletion_requests": settings.GALLERY_DELETION_REQUESTS_ENABLED is True,
            "asset_removal": settings.GALLERY_ASSET_REMOVAL_ENABLED is True,
            "execution": settings.GALLERY_DELETION_EXECUTION_ENABLED is True,
        }, indent=2))

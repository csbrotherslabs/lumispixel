"""Report effective feature gates without touching the database or storage."""
import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config.gallery_activation import development_identity, pin_path

from apps.galleries.ownership_flags import management_enabled


class Command(BaseCommand):
    help = "Show why normal local gallery ownership is on or off. No database access."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--pin-development", action="store_true",
                            help="Register the current verified development targets for this OS user.")

    def handle(self, *args, **options):
        ordinary = settings.SETTINGS_MODULE == "config.settings"
        reasons = list(settings.GALLERY_LOCAL_BLOCKERS)
        if options.get("pin_development"):
            if not ordinary or reasons != ["development_pin_missing"]:
                raise CommandError("Registration unavailable. Run diagnose_gallery_access without arguments.")
            identity, problems = development_identity(os.environ, settings.DATABASES["default"])
            if problems:
                raise CommandError("Development target validation failed.")
            path = pin_path()
            try:
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with path.open("x", encoding="ascii") as output:
                    output.write(identity + "\n")
            except OSError as exc:
                raise CommandError("Could not create the development pin. Existing pins are never replaced.") from exc
            self.stdout.write("Development targets registered. Restart the server and run the strict preflight.")
            return
        stage = os.environ.get("LUMISPIXEL_GALLERY_STAGE")
        if ordinary and stage == "off":
            reasons.append("explicit_stage_off")
        if ordinary and not reasons and not management_enabled():
            reasons.append("ownership_overridden_after_settings_load")
        self.stdout.write(json.dumps({
            "normal_settings": ordinary,
            "local_blockers": reasons,
            "blockers_apply_to": "permanent_execution" if (
                ordinary and reasons and settings.GALLERY_ASSET_REMOVAL_ENABLED is True
            ) else "profile",
            "stage_override": stage if ordinary else "separate_profile",
            "ownership": management_enabled(),
            "deletion_requests": settings.GALLERY_DELETION_REQUESTS_ENABLED is True,
            "asset_removal": settings.GALLERY_ASSET_REMOVAL_ENABLED is True,
            "execution": settings.GALLERY_DELETION_EXECUTION_ENABLED is True,
        }, indent=2))

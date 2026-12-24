"""Prepare synthetic identities only in the dedicated local gallery UAT profile."""
from getpass import getpass

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from config.gallery_uat import local_flags


class Command(BaseCommand):
    help = "Create three non-staff gallery UAT identities without changing existing accounts."

    def handle(self, *args, **options):
        db = connection.settings_dict
        if (settings.SETTINGS_MODULE != "config.settings_gallery_uat"
                or getattr(settings, "GALLERY_UAT_ISOLATED", False) is not True
                or db["NAME"] != "lumispixel_uat" or settings.GALLERY_DELETION_EXECUTION_ENABLED is not False):
            raise CommandError("Use the isolated gallery UAT profile only.")
        local_flags("off", debug=settings.DEBUG, database=db, environment=settings.GALLERY_STORAGE_ENVIRONMENT,
                    storage=settings.GALLERY_STORAGE_BACKEND, uploads=settings.USER_UPLOAD_STORAGE_BACKEND)
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            if cursor.fetchone()[0] != "lumispixel_uat":
                raise CommandError("Unexpected database destination.")
        accounts = {"studio@example.test": "Golden Moments Photography",
                    "jessica@example.test": "Jessica", "michael@example.test": "Michael"}
        if User.objects.filter(email__in=accounts).exists():
            raise CommandError("UAT accounts already exist. No passwords or records changed.")
        password = getpass("New local-only password for the three synthetic accounts (12+ characters): ")
        if len(password) < 12 or password != getpass("Confirm local password: "):
            raise CommandError("Use matching passwords of at least 12 characters.")
        try:
            for email, name in accounts.items():
                validate_password(password, User(email=email, first_name=name))
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        with transaction.atomic():
            for email, name in accounts.items():
                studio = email == "studio@example.test"
                user = User.objects.create_user(
                    email=email, password=password, first_name=name,
                    primary_role=User.PrimaryRole.PHOTOGRAPHER if studio else User.PrimaryRole.CLIENT,
                    last_active_workspace=User.Workspace.PHOTOGRAPHER if studio else User.Workspace.CLIENT,
                    account_status=User.AccountStatus.ACTIVE, onboarding_completed=True,
                    email_verified=True, email_verified_at=timezone.now(),
                )
                profile = PhotographerProfile if studio else ClientProfile
                defaults = {"display_name": name, "onboarding_completed": True}
                if studio:
                    defaults["business_name"] = name
                profile.objects.update_or_create(user=user, defaults=defaults)
        self.stdout.write(self.style.SUCCESS("Created " + ", ".join(accounts)))

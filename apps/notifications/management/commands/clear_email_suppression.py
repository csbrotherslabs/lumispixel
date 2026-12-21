from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.notifications.suppression import clear


class Command(BaseCommand):
    help = "Record verified suppression clearance; never submits or retries an email."

    def add_arguments(self, parser):
        parser.add_argument("--recipient-hash", required=True)
        parser.add_argument("--actor-id", required=True)
        parser.add_argument("--reason", required=True)

    def handle(self, *args, **options):
        try:
            user = get_user_model().objects.get(pk=options["actor_id"])
            clear(recipient_hash=options["recipient_hash"], user=user, reason=options["reason"])
        except (get_user_model().DoesNotExist, ValidationError, PermissionDenied):
            raise CommandError("Suppression clearance is not eligible.") from None
        self.stdout.write("Suppression cleared. No email was sent.")

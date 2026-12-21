from email.utils import parseaddr
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from apps.notifications.payload_crypto import keyring
from apps.notifications.brevo_transport import recipients_allowed


class Command(BaseCommand):
    help = "Check email configuration without sending messages or printing secrets."

    def add_arguments(self, parser):
        parser.add_argument('--require-cutover', action='store_true', help='Require an explicitly configured historical reconciliation boundary.')

    def handle(self, *args, **options):
        failures = []
        def check(label, passed):
            self.stdout.write(f"{label}: {'PASS' if passed else 'NOT READY'}")
            if not passed:
                failures.append(label)

        transport = settings.TRANSACTIONAL_EMAIL_TRANSPORT
        check("Transport", transport in ("smtp", "brevo"))
        try:
            validate_email(parseaddr(settings.DEFAULT_FROM_EMAIL)[1])
            sender_valid = True
        except Exception:
            sender_valid = False
        check("Sender syntax", sender_valid)
        from apps.notifications.email_delivery import public_url
        try:
            public_url()
            origin_valid = True
        except (ValueError, TypeError, ImproperlyConfigured):
            origin_valid = False
        check("Public URL", origin_valid)
        try:
            keyring()
            keys_valid = True
        except Exception:
            keys_valid = False
        check("Encryption keys", keys_valid)
        if transport == "brevo":
            check("Brevo credential present", bool(settings.BREVO_API_KEY.strip()))
            production = not settings.DEBUG and settings.EMAIL_BREVO_PRODUCTION_ENABLED
            allowed = settings.EMAIL_DEV_RECIPIENT_ALLOWLIST
            try:
                for address in allowed:
                    validate_email(address)
                valid_allowlist = bool(allowed)
            except Exception:
                valid_allowlist = False
            check("Live recipient policy", production or (valid_allowlist and recipients_allowed(allowed)))
            self.stdout.write("Webhook token: " + ("configured" if settings.BREVO_WEBHOOK_TOKEN else "not configured"))
        try:
            cutoff = parse_datetime(settings.EMAIL_RECONCILIATION_START or "")
            valid_cutoff = bool(cutoff and timezone.is_aware(cutoff) and cutoff <= timezone.now())
        except (ValueError, TypeError):
            valid_cutoff = False
        if options.get("require_cutover"):
            check("Business reconciliation cutover", valid_cutoff)
        else:
            self.stdout.write("Business reconciliation: " + ("configured" if valid_cutoff else "not configured or invalid"))
        check("Retention setting", settings.EMAIL_TERMINAL_PAYLOAD_RETENTION_DAYS >= 0)
        if failures:
            raise CommandError("Email configuration not ready: " + ", ".join(failures))
        self.stdout.write(self.style.SUCCESS("Local configuration checks passed; provider connectivity not tested."))

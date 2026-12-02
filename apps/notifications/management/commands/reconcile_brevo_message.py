"""Read-only operator recovery of one local provider attempt."""
from django.core.management.base import BaseCommand, CommandError
from apps.notifications.models import EmailAttempt
from apps.notifications.provider_lookup import fetch_evidence, recipient_outcomes
from apps.notifications.brevo_transport import recipients_allowed
from apps.notifications.provider_reconciliation import reconcile_provider_events

class Command(BaseCommand):
    help = "Recover evidence by message ID or correlation tag; never resend."

    def add_arguments(self, parser):
        parser.add_argument("attempt_id", type=int)

    def handle(self, *args, **options):
        attempt = EmailAttempt.objects.select_related("delivery").filter(
            pk=options["attempt_id"], transport="brevo").first()
        if not attempt or not recipients_allowed(attempt.delivery.recipients):
            raise CommandError("Unknown attempt or recipient policy blocked lookup.")
        try:
            count = fetch_evidence(attempt)
        except Exception:
            raise CommandError("Provider lookup failed; no email was sent.") from None
        result = reconcile_provider_events()
        attempt.refresh_from_db()
        outcomes = list(recipient_outcomes(attempt).values())
        self.stdout.write(f"Matched evidence: {count}; recovered: {result['recovered']}; outcomes: {outcomes}; no email submitted.")

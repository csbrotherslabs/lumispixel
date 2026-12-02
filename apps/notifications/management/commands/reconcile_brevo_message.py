"""Explicit operator lookup, scoped to a known local attempt."""
import json
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.dateparse import parse_datetime
from apps.notifications.brevo_transport import NoRedirect, recipients_allowed
from apps.notifications.brevo_webhook import parse_event, persist_event
from apps.notifications.models import EmailAttempt
from apps.notifications.provider_reconciliation import reconcile_provider_events


class Command(BaseCommand):
    help = "Recover provider evidence for one known local Brevo attempt; never resend."

    def add_arguments(self, parser):
        parser.add_argument("attempt_id", type=int)

    def handle(self, *args, **options):
        attempt = EmailAttempt.objects.select_related("delivery").filter(
            pk=options["attempt_id"], transport="brevo").exclude(provider_message_id="").first()
        if not attempt or not settings.BREVO_API_KEY:
            raise CommandError("Known provider message ID and API credential required.")
        if not recipients_allowed(attempt.delivery.recipients):
            raise CommandError("Recipient policy blocked lookup.")
        allowed = {r.strip().casefold() for r in attempt.delivery.recipients}
        query = urlencode({"messageId": attempt.provider_message_id, "days": 30, "limit": 100})
        request = Request("https://api.brevo.com/v3/smtp/statistics/events?" + query,
            headers={"api-key": settings.BREVO_API_KEY, "Accept": "application/json"})
        try:
            with build_opener(NoRedirect()).open(request, timeout=20) as response:
                raw = response.read(1048577)
                if len(raw) > 1048576:
                    raise ValueError()
                rows = json.loads(raw)["events"]
                if not isinstance(rows, list):
                    raise ValueError()
        except Exception:
            raise CommandError("Provider lookup failed; no email was sent.") from None
        aliases = {"sent": "request", "requests": "request", "hardBounces": "hard_bounce",
                   "softBounces": "soft_bounce", "invalid": "invalid_email", "spamReports": "spam"}
        count = 0
        with transaction.atomic():
            for row in rows:
                if not isinstance(row, dict) or row.get("messageId") != attempt.provider_message_id:
                    continue
                email = row.get("email")
                if not isinstance(email, str) or email.strip().casefold() not in allowed:
                    continue
                try:
                    stamp = parse_datetime(row["date"])
                    if not stamp or stamp.utcoffset() is None:
                        continue
                    parsed = parse_event({"event": aliases.get(row["event"], row["event"]),
                        "email": email, "message-id": row["messageId"],
                        "ts_epoch": int(stamp.timestamp()*1000),
                        "X-Mailin-custom": f"lp:{attempt.delivery.idempotency_key}:{attempt.number}"})
                except (KeyError, ValueError, TypeError, OverflowError):
                    continue
                if parsed:
                    persist_event(parsed)
                    count += 1
        result = reconcile_provider_events()
        self.stdout.write(f"Matched evidence: {count}; recovered: {result['recovered']}; no email submitted.")
        if len(rows) >= 100:
            self.stdout.write("Result limit reached; evidence may be incomplete.")
